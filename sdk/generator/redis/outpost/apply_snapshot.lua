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
