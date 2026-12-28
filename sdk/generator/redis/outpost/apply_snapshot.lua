local cutoff = tonumber(ARGV[1])
local state = redis.call('HGETALL', KEYS[1])
local fields = {}
for i = 1, #state, 2 do fields[state[i]] = state[i + 1] end
-- The pull's reset count when Polar answered: a read after the next reset asks Polar again.
-- Recorded even for an older snapshot it rejects: Redis then holds a newer one than Polar's answer.
if ARGV[7] and fields['reset'] ~= ARGV[7] then
    if ARGV[7] == '' then
        redis.call('HDEL', KEYS[1], 'reset')
    else
        redis.call('HSET', KEYS[1], 'reset', ARGV[7])
    end
end
local current = fields['cold_until']
local previous = fields['snapshot_version']
-- Polar sends each snapshot to every instance: an older one changes nothing.
if (current and tonumber(current) > cutoff)
    or (previous and tonumber(ARGV[2]) < tonumber(previous)) then
    return {}
end
-- Whether the customer is billed on this reducer's meter version: it can change without the
-- totals changing.
if ARGV[8] == '1' then
    redis.call('HSET', KEYS[1], 'is_billed', '1')
elseif ARGV[8] then
    redis.call('HDEL', KEYS[1], 'is_billed')
end
local replaced = {}
if current then replaced = {'cold_until', current} end
-- Polar's totals now cover the buckets before the cutoff. The local copy of each is
-- reported with its pending part, and kept while events Polar has not confirmed remain
-- pending in it, for an hour at most: that pending part is what the local read adds on
-- top of Polar's totals.
local function sealed(start)
    local pending = fields['pending:' .. start .. ':count']
    return not pending or tonumber(pending) <= 0 or tonumber(start) + 3600000000 < cutoff
end
-- A unique reducer's snapshot carries 'u' after the totals, then its values as 'u:' and their
-- hash. They stay out of what goes back to the client: there can be many. Other reducers pay
-- for none of it.
local unique_reducer = ARGV[9] == 'u'
-- A last reducer's snapshot carries its last entry instead, 'l:', its timestamp and its value,
-- or nothing before any event.
local last = not unique_reducer and ARGV[9] or nil
local values, value_count = {}, unique_reducer and #ARGV - 9 or 0
for i = 10, #ARGV do values['cold:' .. ARGV[i]] = true end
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
if not seals and stored('cold_until', ARGV[1]) and stored('cold:count', ARGV[3])
    and stored('cold:sum', ARGV[4]) and stored('cold:min', ARGV[5])
    and stored('cold:max', ARGV[6]) and stored_last()
    and stored_values == value_count and kept_values == value_count then
    redis.call('HSET', KEYS[1], 'snapshot_version', ARGV[2])
    redis.call('EXPIRE', KEYS[1], 86400)
    return {}
end
for i = 1, #dropped, 1000 do
    redis.call('HDEL', KEYS[1], unpack(dropped, i, math.min(i + 999, #dropped)))
end
redis.call('HSET', KEYS[1], 'cold_until', ARGV[1], 'snapshot_version', ARGV[2],
    'cold:count', ARGV[3], 'cold:sum', ARGV[4])
if ARGV[5] ~= '' then redis.call('HSET', KEYS[1], 'cold:min', ARGV[5]) end
if ARGV[6] ~= '' then redis.call('HSET', KEYS[1], 'cold:max', ARGV[6]) end
if last then redis.call('HSET', KEYS[1], 'cold:last', last) end
for i = 10, #ARGV, 1000 do
    local batch = {}
    for j = i, math.min(i + 999, #ARGV) do
        batch[#batch + 1] = 'cold:' .. ARGV[j]
        batch[#batch + 1] = '1'
    end
    redis.call('HSET', KEYS[1], unpack(batch))
end
redis.call('EXPIRE', KEYS[1], 86400)
return replaced
