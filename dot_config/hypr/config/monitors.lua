-- Monitor wiki https://wiki.hypr.land/Configuring/Basics/Monitors/
-- Example: output can be found with hyprctl monitors. Edit variables.lua for the monitor outputs instead of here directly
-- hl.monitor({
--     output    = "MONITOR1",
--     mode      = "1920x1080@60",
--     position  = "0x0",
--     scale     = "1",
-- })


-- Main Monitor: Dell P2715Q
hl.monitor({
    output    = "DP-2",
    mode      = "preferred",
    position  = "0x0",
    scale     = "1.5",
})

-- Second Monitor: Sceptre C27 (Rotated)
hl.monitor({
    output    = "DP-3",
    mode      = "preferred",
    position  = "auto-right",
    scale     = "1",
    transform = 3, -- 1 = 90 deg, 2 = 180 deg, 3 = 270 deg
})
