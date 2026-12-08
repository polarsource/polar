-- A customer's grants check in one command. KEYS are the grants, the missing marker and the pull;
-- ARGV the fields any of which answers yes. Returns the marker's retry_at, the grants' version and
-- reset count, 1 when a field is held, then the pull's reset and fetch counts.
redis.call('EXPIRE', KEYS[1], 86400)
local held = 0
for i = 1, #ARGV do
    if redis.call('HEXISTS', KEYS[1], ARGV[i]) == 1 then
        held = 1
        break
    end
end
local grants = redis.call('HMGET', KEYS[1], 'version', 'reset')
local pull = redis.call('HMGET', KEYS[3], 'reset', 'fetched')
return {redis.call('HGET', KEYS[2], 'retry_at'), grants[1], grants[2], held, pull[1], pull[2]}
