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
    -- A settled event tracked again counts nothing: a rejected one for as long as its pending
    -- hash lives, an acknowledged one until its bucket ends and the seal had 5 minutes to count it.
    if settled_key then
        for offset = 1, #ids, BATCH do
            local fields = {}
            for i = offset, math.min(offset + BATCH - 1, #ids) do
                fields[#fields + 1] = ids[i]
                fields[#fields + 1] = '1'
            end
            redis.call('HSET', settled_key, unpack(fields))
        end
        if mode == 'reject' then
            redis.call('EXPIRE', settled_key, 3900)
        else
            -- A bucket is 300 s, its start in microseconds. Never shortens a rejection's hour.
            local until_seconds = math.floor(tonumber(start) / 1000000) + 600
            redis.call('EXPIREAT', settled_key, until_seconds, 'NX')
            redis.call('EXPIREAT', settled_key, until_seconds, 'GT')
        end
    end
    -- Polar received the events but no snapshot counts them yet: a cold bucket keeps them
    -- pending for the snapshot that will, a hot one counts them whole either way.
    if mode == 'ack' and not hot then
        return redis.call('EXISTS', pending_key) == 1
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
    if mode == 'ack' then
        redis.call('HINCRBY', state, confirmed .. 'count', removed)
        if removed_min then
            local accepted = redis.call('HMGET', state, confirmed .. 'min', confirmed .. 'max')
            local low, high = tonumber(accepted[1]), tonumber(accepted[2])
            redis.call('HSET', state,
                confirmed .. 'min', low and math.min(low, removed_min) or removed_min,
                confirmed .. 'max', high and math.max(high, removed_max) or removed_max)
        end
        if removed_last and is_after(removed_last, redis.call('HGET', state, confirmed .. 'last')) then
            redis.call('HSET', state, confirmed .. 'last', removed_last)
        end
    elseif mode == 'reject' and hot then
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
