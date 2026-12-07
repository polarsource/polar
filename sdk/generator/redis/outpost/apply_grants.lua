-- Replaces a customer's grants with Polar's snapshot, in one command. KEYS are the grants and the
-- missing marker; ARGV[1] is '1' for a pulled snapshot, ARGV[2] its version, ARGV[3] the pull's
-- reset count when Polar answered, '' for none, then the fields the grants hold. Returns 0 and
-- writes nothing for a pulled snapshot of grants Redis does not hold, or an older snapshot.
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
for i = 4, #ARGV, 1000 do
    local batch = {}
    for j = i, math.min(i + 999, #ARGV) do
        batch[#batch + 1] = ARGV[j]
        batch[#batch + 1] = '1'
    end
    redis.call('HSET', KEYS[1], unpack(batch))
end
redis.call('EXPIRE', KEYS[1], 86400)
return 1
