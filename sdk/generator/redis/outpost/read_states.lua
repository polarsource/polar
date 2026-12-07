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
