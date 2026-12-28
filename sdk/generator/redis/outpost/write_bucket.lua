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
