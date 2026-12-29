local mp = require 'mp'
local opts = {pair_token = ''}
require('mp.options').read_options(opts, 'review_choice')
local last = -10
local function select_at(x, y)
    local d = mp.get_property_native('osd-dimensions')
    if not d or opts.pair_token == '' then return end
    local x1, x2 = d.ml or 0, d.w - (d.mr or 0)
    local y1, y2 = d.mt or 0, d.h - (d.mb or 0)
    if x < x1 or x >= x2 or y < y1 or y >= y2 then return end
    if mp.get_time() - last < 0.45 then return end
    last = mp.get_time()
    mp.commandv('script-message', 'review-choice', x < (x1+x2)/2 and 'left' or 'right', opts.pair_token)
end
if opts.pair_token ~= '' then
mp.add_forced_key_binding('MBTN_LEFT', 'review-choice', function()
    local p = mp.get_property_native('mouse-pos')
    if p and p.hover then select_at(p.x, p.y) end
end)
-- The native Qt parent can receive Windows mouse events instead of mpv.
mp.register_script_message('review-pointer', function(x, y, token)
    if token ~= opts.pair_token then return end
    local d = mp.get_property_native('osd-dimensions')
    x, y = tonumber(x), tonumber(y)
    if not d or not x or not y or x < 0 or x >= 1 or y < 0 or y >= 1 then return end
    select_at(x*d.w, y*d.h)
end)
mp.add_forced_key_binding('MBTN_LEFT_DBL', 'review-no-double', function() end)

end

local keys = {m='M',M='M',SPACE='Space', ESC='Escape', F11='F11',LEFT='Left',RIGHT='Right'}
if opts.pair_token ~= '' then keys['1']='1'; keys['2']='2'; keys.KP1='1'; keys.KP2='2'; keys.UP='Up'; keys.DOWN='Down' end
for key, name in pairs(keys) do
    local action = name
    mp.add_forced_key_binding(key, 'workbench-'..key, function()
        mp.commandv('script-message', 'workbench-key', action)
    end, {repeatable=false})
end
