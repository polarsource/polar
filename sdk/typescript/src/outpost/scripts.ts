export const APPLY_GRANTS_SCRIPT = `
-- Replaces a customer's grants with Polar's snapshot, in one command. KEYS are the grants and the
-- missing marker; ARGV[1] is '1' for a pulled snapshot, ARGV[2] its version, ARGV[3] the pull's
-- reset count when Polar answered, '' for none, then each field the grants hold and the benefit it
-- grants. Returns 0 and writes nothing for a pulled snapshot of grants Redis does not hold, or an
-- older snapshot.
if ARGV[1] == '1' and redis.call('EXISTS', KEYS[1]) == 0 then
    return 0
end
local stored = redis.call('HGET', KEYS[1], 'version')
if stored and tonumber(stored) > tonumber(ARGV[2]) then
    return 0
end
redis.call('DEL', KEYS[1], KEYS[2])
redis.call('HSET', KEYS[1], 'version', ARGV[2])
if ARGV[3] ~= '' then
    redis.call('HSET', KEYS[1], 'reset', ARGV[3])
end
for i = 4, #ARGV, 2000 do
    redis.call('HSET', KEYS[1], unpack(ARGV, i, math.min(i + 1999, #ARGV)))
end
redis.call('EXPIRE', KEYS[1], 86400)
return 1
`;

export const READ_GRANTS_SCRIPT = `
-- A customer's grants check in one command. KEYS are the grants, the missing marker and the pull;
-- ARGV the fields any of which answers yes. Returns the marker's retry_at, the grants' version and
-- reset count, the benefit of the first field held, then the pull's reset and fetch counts.
redis.call('EXPIRE', KEYS[1], 86400)
local held = false
for i = 1, #ARGV do
    held = redis.call('HGET', KEYS[1], ARGV[i])
    if held then
        break
    end
end
local grants = redis.call('HMGET', KEYS[1], 'version', 'reset')
local pull = redis.call('HMGET', KEYS[3], 'reset', 'fetched')
return {redis.call('HGET', KEYS[2], 'retry_at'), grants[1], grants[2], held, pull[1], pull[2]}
`;

export const READ_STATES_SCRIPT = `
-- A customer's read in one command: for each reducer, KEYS holds its state and its missing marker,
-- and the last key is the pull, whose reset and fetch count go back after the reads. ARGV names, per reducer, the statistics the reader adds up,
-- comma-separated, or none for its readiness alone. A state keeps cold_until, reset, is_billed and those
-- statistics of the groups the read counts: the cold totals, the pending part of cold buckets,
-- the hot buckets. Values go back as stored; the reader adds them up.
local reads = {}
for i = 1, #ARGV do
    local state = KEYS[2 * i - 1]
    redis.call('EXPIRE', state, 86400)
    local fields = redis.call('HGETALL', state)
    local wanted = {}
    for statistic in string.gmatch(ARGV[i], '[^,]+') do
        wanted[statistic] = true
    end
    local cold_until
    for j = 1, #fields, 2 do
        if fields[j] == 'cold_until' then
            cold_until = tonumber(fields[j + 1])
        end
    end
    local kept = {}
    -- A unique reducer's read is its number of distinct values, never the values themselves.
    local values = wanted['u'] and {} or nil
    local distinct = 0
    for j = 1, #fields, 2 do
        local field = fields[j]
        local keep = field == 'cold_until' or field == 'reset' or field == 'is_billed'
        local group, statistic = string.match(field, '^(.+):(%a+)$')
        if values and string.find(field, ':u:', 1, true) then
            local kind, start = string.match(field, '^(%a+):(%-?%d+):u:')
            local counts
            if kind == 'bucket' then
                counts = cold_until == nil or tonumber(start) >= cold_until
            elseif kind == 'pending' then
                counts = cold_until ~= nil and tonumber(start) < cold_until
            else
                counts = string.sub(field, 1, 7) == 'cold:u:'
            end
            local value = string.match(field, 'u:%x+$')
            if counts and not values[value] then
                values[value] = true
                distinct = distinct + 1
            end
        elseif not keep and group and wanted[statistic] then
            if group == 'cold' then
                keep = true
            else
                local kind, start = string.match(group, '^(%a+):(%-?%d+)$')
                start = tonumber(start)
                if kind == 'bucket' then
                    keep = cold_until == nil or start >= cold_until
                elseif kind == 'invalid' then
                    keep = cold_until == nil or start >= cold_until
                elseif kind == 'pending' then
                    keep = cold_until ~= nil and start < cold_until
                end
            end
        end
        if keep then
            kept[#kept + 1] = field
            kept[#kept + 1] = fields[j + 1]
        end
    end
    if values then
        kept[#kept + 1] = 'unique'
        kept[#kept + 1] = tostring(distinct)
    end
    reads[i] = {redis.call('HGET', KEYS[2 * i], 'retry_at'), kept}
end
reads[#ARGV + 1] = redis.call('HGET', KEYS[#KEYS], 'reset')
reads[#ARGV + 2] = redis.call('HGET', KEYS[#KEYS], 'fetched')
return reads
`;

export const PREPARE_SNAPSHOT_SCRIPT = `
-- What a snapshot needs before it applies, in one command. KEYS are the state and the missing
-- marker; ARGV[1] is '1' for a pulled snapshot, ARGV[2] its cold_until. A pulled snapshot of a
-- state Redis does not hold goes no further: false. Otherwise the customer is known again, and
-- the reply is the start of each bucket the snapshot seals that still holds pending events.
if ARGV[1] == '1' and redis.call('EXISTS', KEYS[1]) == 0 then
    return false
end
redis.call('DEL', KEYS[2])
local cold_until = tonumber(ARGV[2])
local sealed = {}
local fields = redis.call('HGETALL', KEYS[1])
for i = 1, #fields, 2 do
    local start = string.match(fields[i], '^pending:(%-?%d+):count$')
    if start and tonumber(start) < cold_until and tonumber(fields[i + 1]) > 0 then
        sealed[#sealed + 1] = start
    end
end
return sealed
`;

export const PUSH_TELEMETRY_SCRIPT = `
-- An instance's exports in one command. KEYS are the spans and the metrics lists; ARGV[1] is how
-- many exports each list keeps, the newest; ARGV[2] how many of the values after it are spans,
-- the rest being metrics.
local spans = tonumber(ARGV[2])
local ranges = {{3, 2 + spans}, {3 + spans, #ARGV}}
for i, key in ipairs(KEYS) do
    local first, last = ranges[i][1], ranges[i][2]
    if last >= first then
        redis.call('RPUSH', key, unpack(ARGV, first, last))
        redis.call('LTRIM', key, -tonumber(ARGV[1]), -1)
    end
end
return 1
`;

export const WRITE_BUCKET_SCRIPT = `
-- A last reducer's entry is 'l:', the event's timestamp and its value: the latest counts, the
-- greatest value on a tie, as on Polar.
local function is_after(entry, other)
    if not other then return true end
    local at, value = string.match(entry, '^l:(%-?%d+):(.+)$')
    local other_at, other_value = string.match(other, '^l:(%-?%d+):(.+)$')
    at, other_at = tonumber(at), tonumber(other_at)
    return at > other_at or (at == other_at and tonumber(value) > tonumber(other_value))
end
local bucket = 'bucket:' .. ARGV[1] .. ':'
local pending = 'pending:' .. ARGV[1] .. ':'
-- ARGV[2] is the event's value: a number, 'u:' and the hash of a unique value, a last reducer's
-- entry, or nothing when it only counts.
local unique = string.sub(ARGV[2], 1, 2) == 'u:'
local last = string.sub(ARGV[2], 1, 2) == 'l:'
local value = ARGV[2] ~= '' and tonumber(ARGV[2]) or nil
assert(unique or last or ARGV[2] == '' or (value and value == value and math.abs(value) ~= math.huge),
    'Invalid value')
-- An event Polar already settled, KEYS[3], counts nothing tracked again.
if redis.call('HEXISTS', KEYS[3], ARGV[3]) == 1 then
    return 0
end
local total = tonumber(redis.call('HGET', KEYS[1], bucket .. 'sum') or '0') + (value or 0)
assert(total == total and math.abs(total) ~= math.huge, 'Aggregation values must be finite')
-- One event pending, under its external_id, ARGV[3]. An external_id Polar has not confirmed yet:
-- tracking it again changes nothing.
if redis.call('HSETNX', KEYS[2], ARGV[3], ARGV[2]) == 0 then
    return 0
end
-- Every local event counts in its bucket; the pending part is what Polar has not confirmed.
for _, prefix in ipairs({bucket, pending}) do
    if unique then
        -- Events per value: a confirm or a reject takes one event off.
        redis.call('HINCRBY', KEYS[1], prefix .. ARGV[2], 1)
    else
        redis.call('HINCRBYFLOAT', KEYS[1], prefix .. 'sum', value and ARGV[2] or '0')
    end
    redis.call('HINCRBY', KEYS[1], prefix .. 'count', 1)
    if value then
        for _, func in ipairs({'min', 'max'}) do
            local stored = redis.call('HGET', KEYS[1], prefix .. func)
            local previous = stored and tonumber(stored)
            if not previous or (func == 'min' and value < previous)
                or (func == 'max' and value > previous) then
                redis.call('HSET', KEYS[1], prefix .. func, ARGV[2])
            end
        end
    end
    if last and is_after(ARGV[2], redis.call('HGET', KEYS[1], prefix .. 'last')) then
        redis.call('HSET', KEYS[1], prefix .. 'last', ARGV[2])
    end
end
-- Events nobody confirms are forgotten an hour after the last write to their bucket. A state
-- nobody reads, writes or snapshots for a day is forgotten too: the next read rebuilds it from
-- Polar's snapshot.
redis.call('EXPIRE', KEYS[2], 3900)
redis.call('EXPIRE', KEYS[1], 86400)
return 1
`;

export const COMMIT_PULL_SCRIPT = `
-- Saves the cursor once a page of changes is applied. Returns 0 and saves nothing when this
-- instance no longer holds the pull lock: once the lock expired, another instance may pull.
local pull = KEYS[1]
local lock = KEYS[2]
local token = ARGV[1]
local cursor = ARGV[2]
local pulled_at = ARGV[3]
local next_poll_in = ARGV[4]
-- '1' on the last page: the pull is over and the lock goes.
local last_page = ARGV[5] == '1'

if redis.call('GET', lock) ~= token then
    return 0
end
redis.call('HSET', pull, 'cursor', cursor, 'pulled_at', pulled_at, 'next_poll_in', next_poll_in)
-- A pull that succeeds ends the backoff.
redis.call('HDEL', pull, 'failures', 'retry_at')
if last_page then
    redis.call('DEL', lock)
end
return 1
`;

export const APPLY_SNAPSHOT_SCRIPT = `
local BATCH = 1000
local cutoff = tonumber(ARGV[1])
local state = redis.call('HGETALL', KEYS[1])
local fields = {}
for i = 1, #state, 2 do fields[state[i]] = state[i + 1] end
local current = fields['cold_until']
local previous = fields['snapshot_version']
-- Polar sends each snapshot to every instance: an older one changes nothing.
if (current and tonumber(current) > cutoff)
    or (previous and tonumber(ARGV[2]) < tonumber(previous)) then
    -- The pull's reset count when Polar answered: a read after the next reset asks Polar again.
    -- Recorded even for an older snapshot it rejects, unless it came from an unconfirmed answer.
    if ARGV[7] and ARGV[7] ~= '-1' and fields['reset'] ~= ARGV[7] then
        if ARGV[7] == '' then
            redis.call('HDEL', KEYS[1], 'reset')
        else
            redis.call('HSET', KEYS[1], 'reset', ARGV[7])
        end
    end
    return {}
end
local function is_after(entry, other)
    if not other then return true end
    local at, value = string.match(entry, '^l:(%-?%d+):(.+)$')
    local other_at, other_value = string.match(other, '^l:(%-?%d+):(.+)$')
    at, other_at = tonumber(at), tonumber(other_at)
    return at > other_at or (at == other_at and tonumber(value) > tonumber(other_value))
end
local mode = ARGV[9]
local guarded = mode == 'g' or mode == 'gu' or mode == 'gl'
local unique_reducer = mode == 'u' or mode == 'gu'
-- A last reducer's snapshot carries its last entry instead, 'l:', its timestamp and its value,
-- or nothing before any event.
local last = mode == 'gl' and ARGV[10] or (not guarded and not unique_reducer and mode or nil)
local values, value_count = {}, 0
local cursor = 10
if mode == 'u' then
    value_count = #ARGV - 9
    for i = 10, #ARGV do values['cold:' .. ARGV[i]] = true end
    cursor = #ARGV + 1
elseif mode == 'gu' then
    value_count = tonumber(ARGV[10])
    for i = 11, 10 + value_count do values['cold:' .. ARGV[i]] = true end
    cursor = 11 + value_count
elseif mode == 'gl' then
    cursor = 11
end
local buckets = {}
local buckets_by_start = {}
if guarded then
    local num_buckets = (#KEYS - 1) / 2
    for i = 1, num_buckets do
        local start = ARGV[cursor]
        local asked_count = tonumber(ARGV[cursor + 1])
        local asked_set = {}
        for j = cursor + 2, cursor + 1 + asked_count do
            asked_set[ARGV[j]] = true
        end
        cursor = cursor + 2 + asked_count
        local confirmed_count = tonumber(ARGV[cursor])
        local confirmed_ids = {}
        for j = cursor + 1, cursor + confirmed_count do
            confirmed_ids[#confirmed_ids + 1] = ARGV[j]
        end
        cursor = cursor + 1 + confirmed_count
        local entry = {
            start = start,
            pending_key = KEYS[2 * i],
            settled_key = KEYS[2 * i + 1],
            asked_set = asked_set,
            confirmed_ids = confirmed_ids,
        }
        buckets[#buckets + 1] = entry
        buckets_by_start[start] = entry
    end
    -- Abort without mutating anything if any bucket sealed by this snapshot has a pending event
    -- that was not included in the confirm request.
    for field, val in pairs(fields) do
        local start = string.match(field, '^pending:(%-?%d+):count$')
        if start and tonumber(val) > 0 and tonumber(start) < cutoff
            and tonumber(start) + 3600000000 >= cutoff then
            local entry = buckets_by_start[start]
            if not entry then
                return false
            end
            for _, id in ipairs(redis.call('HKEYS', entry.pending_key)) do
                if not entry.asked_set[id] then
                    return false
                end
            end
        end
    end
end
-- The pull's reset count when Polar answered: a read after the next reset asks Polar again.
if ARGV[7] and fields['reset'] ~= ARGV[7] then
    if ARGV[7] == '' then
        redis.call('HDEL', KEYS[1], 'reset')
    else
        redis.call('HSET', KEYS[1], 'reset', ARGV[7])
    end
end
-- Whether the customer is billed on this reducer's meter version: it can change without the
-- totals changing.
if ARGV[8] == '1' then
    redis.call('HSET', KEYS[1], 'is_billed', '1')
elseif ARGV[8] then
    redis.call('HDEL', KEYS[1], 'is_billed')
end
local function value_of(entry)
    return entry ~= '' and tonumber(entry) or nil
end
local remaining_pending = {}
local settled_any = false
if guarded then
    for _, entry in ipairs(buckets) do
        local start = entry.start
        local ids = entry.confirmed_ids
        if tonumber(start) < cutoff and #ids > 0 then
            for offset = 1, #ids, BATCH do
                local settled_fields = {}
                for i = offset, math.min(offset + BATCH - 1, #ids) do
                    settled_fields[#settled_fields + 1] = ids[i]
                    settled_fields[#settled_fields + 1] = '1'
                end
                redis.call('HSET', entry.settled_key, unpack(settled_fields))
            end
            redis.call('EXPIRE', entry.settled_key, 3900)
            local pending = 'pending:' .. start .. ':'
            local gone, seen, uniques = {}, {}, {}
            local removed, sum = 0, 0
            local unique = false
            local min = tonumber(fields[pending .. 'min'])
            local max = tonumber(fields[pending .. 'max'])
            local latest = fields[pending .. 'last']
            local extremum = false
            for offset = 1, #ids, BATCH do
                local last_idx = math.min(offset + BATCH - 1, #ids)
                local entries = redis.call('HMGET', entry.pending_key, unpack(ids, offset, last_idx))
                for i, raw in ipairs(entries) do
                    local id = ids[offset + i - 1]
                    if raw and not seen[id] then
                        seen[id] = true
                        gone[#gone + 1] = id
                        removed = removed + 1
                        local value = value_of(raw)
                        if string.sub(raw, 1, 2) == 'u:' then
                            unique = true
                            uniques[raw] = (uniques[raw] or 0) + 1
                        elseif string.sub(raw, 1, 2) == 'l:' then
                            if raw == latest then extremum = true end
                        elseif value then
                            sum = sum + value
                            if value == min or value == max then extremum = true end
                        end
                    end
                end
            end
            if removed > 0 then
                settled_any = true
                for offset = 1, #gone, BATCH do
                    redis.call('HDEL', entry.pending_key, unpack(gone, offset, math.min(offset + BATCH - 1, #gone)))
                end
                local count = tonumber(redis.call('HINCRBY', KEYS[1], pending .. 'count', -removed))
                remaining_pending[start] = count
                if unique then
                    if count > 0 then
                        for value, events in pairs(uniques) do
                            if tonumber(redis.call('HINCRBY', KEYS[1], pending .. value, -events)) <= 0 then
                                redis.call('HDEL', KEYS[1], pending .. value)
                            end
                        end
                    end
                else
                    redis.call('HINCRBYFLOAT', KEYS[1], pending .. 'sum', -sum)
                end
                if count <= 0 then
                    redis.call('HDEL', KEYS[1], pending .. 'count', pending .. 'sum', pending .. 'min', pending .. 'max', pending .. 'last')
                elseif extremum then
                    min, max, latest = nil, nil, nil
                    for _, raw in ipairs(redis.call('HVALS', entry.pending_key)) do
                        local value = value_of(raw)
                        if value then
                            if not min or value < min then min = value end
                            if not max or value > max then max = value end
                        elseif string.sub(raw, 1, 2) == 'l:' and is_after(raw, latest) then
                            latest = raw
                        end
                    end
                    if min then
                        redis.call('HSET', KEYS[1], pending .. 'min', tostring(min))
                    else
                        redis.call('HDEL', KEYS[1], pending .. 'min')
                    end
                    if max then
                        redis.call('HSET', KEYS[1], pending .. 'max', tostring(max))
                    else
                        redis.call('HDEL', KEYS[1], pending .. 'max')
                    end
                    if latest then
                        redis.call('HSET', KEYS[1], pending .. 'last', latest)
                    else
                        redis.call('HDEL', KEYS[1], pending .. 'last')
                    end
                end
            end
        end
    end
end
local replaced = {}
if current then replaced = {'cold_until', current} end
-- Polar's totals now cover the buckets before the cutoff. The local copy of each is
-- reported with its pending part, and kept while events Polar has not confirmed remain
-- pending in it, for an hour at most: that pending part is what the local read adds on
-- top of Polar's totals.
local function sealed(start)
    local pending = remaining_pending[start]
    if pending == nil then
        pending = fields['pending:' .. start .. ':count']
    end
    return not pending or tonumber(pending) <= 0 or tonumber(start) + 3600000000 < cutoff
end
-- A unique reducer's snapshot carries its values as 'u:' and their hash. They stay out of what
-- goes back to the client: there can be many. Other reducers pay for none of it.
local stored_values, kept_values = 0, 0
local dropped = {}
local seals = false
for field, value in pairs(fields) do
    local unique = unique_reducer and string.find(field, ':u:', 1, true) ~= nil
    if string.sub(field, 1, 5) == 'cold:' then
        if unique then
            stored_values = stored_values + 1
            if values[field] then kept_values = kept_values + 1 end
        else
            table.insert(replaced, field)
            table.insert(replaced, value)
        end
        table.insert(dropped, field)
    else
        local kind, start = string.match(field, '^(%a+):(%-?%d+):')
        if (kind == 'bucket' or kind == 'pending') and tonumber(start) < cutoff then
            if not unique then
                table.insert(replaced, field)
                table.insert(replaced, value)
            end
            if sealed(start) then
                table.insert(dropped, field)
                seals = true
            end
        elseif (kind == 'confirmed' or kind == 'invalid') and tonumber(start) < cutoff then
            table.insert(dropped, field)
            seals = true
        end
    end
end
-- Numbers, not strings: SDKs in other languages may format the same value differently.
local function stored(field, value)
    if value == '' then return fields[field] == nil end
    return fields[field] ~= nil and tonumber(fields[field]) == tonumber(value)
end
local function stored_last()
    local previous_last = fields['cold:last']
    if not last or not previous_last then return not last and not previous_last end
    local at, value = string.match(last, '^l:(%-?%d+):(.+)$')
    local previous_at, previous_value = string.match(previous_last, '^l:(%-?%d+):(.+)$')
    return tonumber(at) == tonumber(previous_at) and tonumber(value) == tonumber(previous_value)
end
-- The snapshot another instance applied: nothing to write.
if not seals and not settled_any and stored('cold_until', ARGV[1]) and stored('cold:count', ARGV[3])
    and stored('cold:sum', ARGV[4]) and stored('cold:min', ARGV[5])
    and stored('cold:max', ARGV[6]) and stored_last()
    and stored_values == value_count and kept_values == value_count then
    redis.call('HSET', KEYS[1], 'snapshot_version', ARGV[2])
    redis.call('EXPIRE', KEYS[1], 86400)
    return {}
end
for i = 1, #dropped, BATCH do
    redis.call('HDEL', KEYS[1], unpack(dropped, i, math.min(i + BATCH - 1, #dropped)))
end
redis.call('HSET', KEYS[1], 'cold_until', ARGV[1], 'snapshot_version', ARGV[2],
    'cold:count', ARGV[3], 'cold:sum', ARGV[4])
if ARGV[5] ~= '' then redis.call('HSET', KEYS[1], 'cold:min', ARGV[5]) end
if ARGV[6] ~= '' then redis.call('HSET', KEYS[1], 'cold:max', ARGV[6]) end
if last then redis.call('HSET', KEYS[1], 'cold:last', last) end
local hash_start = mode == 'gu' and 11 or 10
for i = hash_start, hash_start + value_count - 1, BATCH do
    local batch = {}
    for j = i, math.min(i + BATCH - 1, hash_start + value_count - 1) do
        batch[#batch + 1] = 'cold:' .. ARGV[j]
        batch[#batch + 1] = '1'
    end
    redis.call('HSET', KEYS[1], unpack(batch))
end
redis.call('EXPIRE', KEYS[1], 86400)
return replaced
`;

export const CONFIRM_SCRIPT = `
-- KEYS holds a state and pending hash per group, plus a settled hash in ack and reject mode.
-- ARGV starts with the mode, then each group's bucket start, ID count and IDs. Returns the
-- position, from 1, of each group whose ack waits in a cold bucket for a snapshot to count it.
local BATCH = 1000
local mode = ARGV[1]
-- An entry is the event's value, or nothing when it only counts. A unique value's entry, 'u:'
-- and its hash, is no number, nor is a last reducer's.
local function value_of(entry)
    return entry ~= '' and tonumber(entry) or nil
end
-- A last reducer's entry is 'l:', the event's timestamp and its value: the latest counts, the
-- greatest value on a tie, as on Polar.
local function is_after(entry, other)
    if not other then return true end
    local at, value = string.match(entry, '^l:(%-?%d+):(.+)$')
    local other_at, other_value = string.match(other, '^l:(%-?%d+):(.+)$')
    at, other_at = tonumber(at), tonumber(other_at)
    return at > other_at or (at == other_at and tonumber(value) > tonumber(other_value))
end
-- Each event of a unique value counts under it: the settled ones come off.
local function take_off(state, prefix, uniques)
    for value, events in pairs(uniques) do
        if tonumber(redis.call('HINCRBY', state, prefix .. value, -events)) <= 0 then
            redis.call('HDEL', state, prefix .. value)
        end
    end
end
local function drop_uniques(state, prefix)
    local fields = {}
    for _, field in ipairs(redis.call('HKEYS', state)) do
        if string.sub(field, 1, #prefix + 2) == prefix .. 'u:' then
            fields[#fields + 1] = field
        end
    end
    for offset = 1, #fields, BATCH do
        redis.call('HDEL', state, unpack(fields, offset, math.min(offset + BATCH - 1, #fields)))
    end
end
local function settle(state, pending_key, start, ids, settled_key)
    local bucket = 'bucket:' .. start .. ':'
    local pending = 'pending:' .. start .. ':'
    local confirmed = 'confirmed:' .. start .. ':'
    local invalid = 'invalid:' .. start .. ':'
    local cutoff = tonumber(redis.call('HGET', state, 'cold_until'))
    local hot = not cutoff or tonumber(start) >= cutoff
    -- A settled event tracked again counts nothing for as long as its pending hash can live.
    if settled_key then
        for offset = 1, #ids, BATCH do
            local fields = {}
            for i = offset, math.min(offset + BATCH - 1, #ids) do
                fields[#fields + 1] = ids[i]
                fields[#fields + 1] = '1'
            end
            redis.call('HSET', settled_key, unpack(fields))
        end
        redis.call('EXPIRE', settled_key, 3900)
    end
    -- Keep acknowledged events pending until a snapshot advances cold_until and confirms them,
    -- so an older in-flight snapshot cannot drop them.
    if mode == 'ack' then
        redis.call('EXPIRE', pending_key, 3900)
        redis.call('EXPIRE', state, 86400)
        return not hot and redis.call('EXISTS', pending_key) == 1
    end
    local gone, seen, uniques = {}, {}, {}
    local removed, sum = 0, 0
    local unique = false
    local current = redis.call('HMGET', state, pending .. 'min', pending .. 'max', pending .. 'last')
    local min, max, latest = tonumber(current[1]), tonumber(current[2]), current[3]
    local extremum = false
    local removed_min, removed_max, removed_last
    for offset = 1, #ids, BATCH do
        local last = math.min(offset + BATCH - 1, #ids)
        local entries = redis.call('HMGET', pending_key, unpack(ids, offset, last))
        for i, entry in ipairs(entries) do
            local id = ids[offset + i - 1]
            if entry and not seen[id] then
                seen[id] = true
                table.insert(gone, id)
                removed = removed + 1
                local value = value_of(entry)
                if string.sub(entry, 1, 2) == 'u:' then
                    unique = true
                    uniques[entry] = (uniques[entry] or 0) + 1
                elseif string.sub(entry, 1, 2) == 'l:' then
                    if is_after(entry, removed_last) then removed_last = entry end
                    if entry == latest then extremum = true end
                elseif value then
                    sum = sum + value
                    removed_min = not removed_min and value or math.min(removed_min, value)
                    removed_max = not removed_max and value or math.max(removed_max, value)
                    if value == min or value == max then extremum = true end
                end
            end
        end
    end
    if removed == 0 then
        return
    end
    for offset = 1, #gone, BATCH do
        redis.call('HDEL', pending_key, unpack(gone, offset, math.min(offset + BATCH - 1, #gone)))
    end
    local count = tonumber(redis.call('HINCRBY', state, pending .. 'count', -removed))
    if unique then
        take_off(state, pending, uniques)
    else
        redis.call('HINCRBYFLOAT', state, pending .. 'sum', -sum)
    end
    if count <= 0 then
        redis.call('HDEL', state, pending .. 'count', pending .. 'sum', pending .. 'min', pending .. 'max',
            pending .. 'last')
        local cutoff = redis.call('HGET', state, 'cold_until')
        -- Polar counts the whole bucket once it is cold: the local copy has nothing left to add.
        if cutoff and tonumber(start) < tonumber(cutoff) then
            redis.call('HDEL', state, bucket .. 'count', bucket .. 'sum', bucket .. 'min', bucket .. 'max',
                bucket .. 'last')
            if unique then drop_uniques(state, bucket) end
        end
    elseif extremum then
        -- Extrema cannot be decremented: read them off the events still pending.
        min, max, latest = nil, nil, nil
        for _, entry in ipairs(redis.call('HVALS', pending_key)) do
            local value = value_of(entry)
            if value then
                if not min or value < min then min = value end
                if not max or value > max then max = value end
            elseif string.sub(entry, 1, 2) == 'l:' and is_after(entry, latest) then
                latest = entry
            end
        end
        for func, value in pairs({min = min, max = max, last = latest}) do
            redis.call('HSET', state, pending .. func, tostring(value))
        end
        if not min then redis.call('HDEL', state, pending .. 'min') end
        if not max then redis.call('HDEL', state, pending .. 'max') end
        if not latest then redis.call('HDEL', state, pending .. 'last') end
    end
    if mode == 'reject' and hot then
        local remaining = tonumber(redis.call('HINCRBY', state, bucket .. 'count', -removed))
        if unique then take_off(state, bucket, uniques) end
        if remaining <= 0 then
            redis.call('HDEL', state, bucket .. 'count', bucket .. 'sum', bucket .. 'min', bucket .. 'max',
                bucket .. 'last')
        elseif not unique then
            redis.call('HINCRBYFLOAT', state, bucket .. 'sum', -sum)
            local legacy = remaining - count > tonumber(redis.call('HGET', state, confirmed .. 'count') or '0')
            for func, removed_edge in pairs({min = removed_min, max = removed_max, last = removed_last}) do
                local stored = redis.call('HGET', state, bucket .. func)
                if removed_edge == (tonumber(stored) or stored) then
                    if legacy then
                        -- Older SDKs did not keep confirmed extrema. Let the read fall back until the bucket seals.
                        redis.call('HSET', state, invalid .. func, '1')
                    else
                        local edges = redis.call('HMGET', state, confirmed .. func, pending .. func)
                        local a, b = tonumber(edges[1]) or edges[1], tonumber(edges[2]) or edges[2]
                        local edge
                        if a and b and func == 'last' then
                            edge = is_after(a, b) and a or b
                        elseif a and b then
                            edge = func == 'min' and math.min(a, b) or math.max(a, b)
                        else
                            edge = a or b
                        end
                        if edge then
                            redis.call('HSET', state, bucket .. func, edge)
                        else
                            redis.call('HDEL', state, bucket .. func)
                        end
                    end
                end
            end
        end
    end
    redis.call('EXPIRE', state, 86400)
end
local waiting, cursor = {}, 2
local stride = mode == '' and 2 or 3
for key = 1, #KEYS, stride do
    local start, count = ARGV[cursor], tonumber(ARGV[cursor + 1])
    local ids = {}
    for i = cursor + 2, cursor + 1 + count do table.insert(ids, ARGV[i]) end
    local settled = stride == 3 and KEYS[key + 2] or nil
    if settle(KEYS[key], KEYS[key + 1], start, ids, settled) then
        waiting[#waiting + 1] = (key - 1) / stride + 1
    end
    cursor = cursor + 2 + count
end
return waiting
`;
