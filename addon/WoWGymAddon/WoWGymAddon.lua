--[[
WoWGymAddon - State Extraction for RL Environment
==================================================

This addon extracts game state and encodes it as colored pixels in a small
frame that can be captured via screenshot. Since WoW addons cannot write
files or use network sockets, this pixel encoding is a workaround.

The addon renders a small grid of colored pixels in the corner of the screen.
Each pixel's RGB values encode specific game state information.

INSTALLATION:
1. Copy this folder to: WoW/Interface/AddOns/WoWGymAddon/
2. Restart WoW or /reload

USAGE:
- The addon automatically displays state in the top-left corner
- Use /wowgym show/hide to toggle display
- Use /wowgym debug to print current state to chat

PIXEL LAYOUT (8x8 = 64 pixels):
Row 0: Player health, mana, rage/energy, combo points, level, flags
Row 1: Player position X (high, mid, low bytes)
Row 2: Player position Y (high, mid, low bytes)
Row 3: Player position Z, rotation
Row 4: Target health, level, distance, flags
Row 5: Combat state, spell cooldowns (1-4)
Row 6: Spell cooldowns (5-8)
Row 7: Buffs/debuffs, misc

Each pixel uses RGB where R,G,B are 0-255, encoding up to 3 bytes per pixel.
]]--

-- Addon namespace
WoWGymAddon = {}
local addon = WoWGymAddon

-- Configuration
local CONFIG = {
    gridSize = 8,           -- 8x8 pixel grid
    pixelSize = 4,          -- Size of each pixel in screen pixels
    updateInterval = 0.033, -- ~30 FPS
    anchorX = 10,           -- Position from left
    anchorY = -10,          -- Position from top
    showDebug = false,
}

-- State storage
local state = {
    player = {},
    target = {},
    spells = {},
    buffs = {},
}

-- Pixel frame storage
local pixelFrames = {}
local mainFrame = nil

--------------------------------------------------------------------------------
-- UTILITY FUNCTIONS
--------------------------------------------------------------------------------

-- Encode a float (like position) into 3 bytes
local function encodeFloat(value, minVal, maxVal)
    -- Normalize to 0-1 range
    local normalized = (value - minVal) / (maxVal - minVal)
    normalized = math.max(0, math.min(1, normalized))
    
    -- Convert to 24-bit integer (0 to 16777215)
    local intValue = math.floor(normalized * 16777215)
    
    -- Split into 3 bytes
    local high = math.floor(intValue / 65536)
    local mid = math.floor((intValue % 65536) / 256)
    local low = intValue % 256
    
    return high, mid, low
end

-- Encode a percentage (0-100) into single byte (0-255)
local function encodePercent(value)
    return math.floor(math.max(0, math.min(100, value)) * 2.55)
end

-- Encode a boolean as 0 or 255
local function encodeBool(value)
    return value and 255 or 0
end

-- Pack multiple small values into RGB
local function packRGB(r, g, b)
    return r or 0, g or 0, b or 0
end

--------------------------------------------------------------------------------
-- STATE COLLECTION
--------------------------------------------------------------------------------

local function updatePlayerState()
    local p = state.player
    
    -- Health and power
    p.health = UnitHealth("player")
    p.maxHealth = UnitHealthMax("player")
    p.healthPct = (p.maxHealth > 0) and (p.health / p.maxHealth * 100) or 0
    
    p.power = UnitPower("player")
    p.maxPower = UnitPowerMax("player")
    p.powerPct = (p.maxPower > 0) and (p.power / p.maxPower * 100) or 0
    p.powerType = UnitPowerType("player")
    
    -- Position
    local map = GetMapInfo() or "unknown"
    local x, y = GetPlayerMapPosition("player")
    p.mapX = x * 100  -- Percentage of map
    p.mapY = y * 100
    
    -- World position (requires C_Timer in retail, approximated here)
    -- In WotLK, we use map position as proxy
    p.posX = x * 10000 - 5000  -- Fake world coords for encoding test
    p.posY = y * 10000 - 5000
    p.posZ = 0  -- Not easily available in WotLK without hacks
    
    -- Rotation (facing)
    p.rotation = GetPlayerFacing() or 0  -- Radians, 0 to 2*pi
    
    -- Level
    p.level = UnitLevel("player")
    
    -- Combat state
    p.inCombat = UnitAffectingCombat("player")
    p.isDead = UnitIsDead("player")
    p.isMoving = GetUnitSpeed("player") > 0
    
    -- Combo points (for rogues/druids)
    p.comboPoints = GetComboPoints("player", "target") or 0
    
    -- Class info
    p.class = select(2, UnitClass("player"))
end

local function updateTargetState()
    local t = state.target
    
    t.exists = UnitExists("target")
    
    if t.exists then
        t.health = UnitHealth("target")
        t.maxHealth = UnitHealthMax("target")
        t.healthPct = (t.maxHealth > 0) and (t.health / t.maxHealth * 100) or 0
        
        t.level = UnitLevel("target")
        t.isDead = UnitIsDead("target")
        t.isHostile = UnitIsEnemy("player", "target")
        t.isFriend = UnitIsFriend("player", "target")
        t.inCombat = UnitAffectingCombat("target")
        
        -- Distance (requires CheckInteractDistance or approximate)
        t.inMeleeRange = CheckInteractDistance("target", 3)  -- ~10 yards
        t.inRange30 = CheckInteractDistance("target", 1)     -- ~28 yards
        
        -- Classification
        t.classification = UnitClassification("target")  -- normal, elite, boss, etc.
        
        -- Casting
        local spell, _, _, _, endTime = UnitCastingInfo("target")
        t.isCasting = spell ~= nil
    else
        t.healthPct = 0
        t.level = 0
        t.isDead = false
        t.isHostile = false
        t.inMeleeRange = false
        t.inRange30 = false
    end
end

local function updateSpellState()
    local s = state.spells
    
    -- Check cooldowns for action bar slots 1-12
    for i = 1, 12 do
        local start, duration, enabled = GetActionCooldown(i)
        local remaining = 0
        
        if start > 0 and duration > 0 then
            remaining = start + duration - GetTime()
            if remaining < 0 then remaining = 0 end
        end
        
        s[i] = {
            onCooldown = remaining > 0,
            cooldownRemaining = remaining,
            isUsable = IsUsableAction(i),
            hasRange = ActionHasRange(i),
            inRange = IsActionInRange(i) == 1,
        }
    end
    
    -- GCD check
    local gcdStart, gcdDuration = GetSpellCooldown(61304)  -- GCD spell ID
    s.gcdActive = gcdStart > 0 and gcdDuration > 0
end

local function updateAllState()
    updatePlayerState()
    updateTargetState()
    updateSpellState()
end

--------------------------------------------------------------------------------
-- PIXEL ENCODING
--------------------------------------------------------------------------------

-- Convert state to pixel colors
local function encodeStateToPixels()
    local pixels = {}
    local p = state.player
    local t = state.target
    local s = state.spells
    
    -- Row 0: Player vitals
    -- Pixel (0,0): Health R, Mana G, Power type B
    pixels[1] = {encodePercent(p.healthPct), encodePercent(p.powerPct), p.powerType or 0}
    -- Pixel (1,0): Combo points R, Level G, Class index B
    local classIndex = ({WARRIOR=1,PALADIN=2,HUNTER=3,ROGUE=4,PRIEST=5,
                         DEATHKNIGHT=6,SHAMAN=7,MAGE=8,WARLOCK=9,DRUID=11})[p.class] or 0
    pixels[2] = {p.comboPoints * 25, p.level, classIndex * 20}
    -- Pixel (2,0): Flags (combat, dead, moving)
    pixels[3] = {encodeBool(p.inCombat), encodeBool(p.isDead), encodeBool(p.isMoving)}
    -- Pixels (3-7, 0): Reserved/padding
    for i = 4, 8 do pixels[i] = {0, 0, 0} end
    
    -- Row 1: Player position X
    local xH, xM, xL = encodeFloat(p.posX, -20000, 20000)
    pixels[9] = {xH, xM, xL}
    -- Fill rest of row 1
    for i = 10, 16 do pixels[i] = {0, 0, 0} end
    
    -- Row 2: Player position Y
    local yH, yM, yL = encodeFloat(p.posY, -20000, 20000)
    pixels[17] = {yH, yM, yL}
    for i = 18, 24 do pixels[i] = {0, 0, 0} end
    
    -- Row 3: Position Z and rotation
    local zH, zM, zL = encodeFloat(p.posZ or 0, -2000, 2000)
    pixels[25] = {zH, zM, zL}
    local rotNorm = math.floor((p.rotation / (2 * math.pi)) * 255)
    pixels[26] = {rotNorm, 0, 0}
    for i = 27, 32 do pixels[i] = {0, 0, 0} end
    
    -- Row 4: Target info
    pixels[33] = {encodePercent(t.healthPct), t.level or 0, encodeBool(t.exists)}
    pixels[34] = {encodeBool(t.isHostile), encodeBool(t.isDead), encodeBool(t.inCombat)}
    pixels[35] = {encodeBool(t.inMeleeRange), encodeBool(t.inRange30), encodeBool(t.isCasting)}
    for i = 36, 40 do pixels[i] = {0, 0, 0} end
    
    -- Row 5: Spell cooldowns 1-4 (one pixel per spell)
    for i = 1, 4 do
        local spell = s[i] or {}
        local cd = spell.cooldownRemaining or 0
        local cdByte = math.min(255, math.floor(cd * 25))  -- 0-10 seconds maps to 0-250
        pixels[40 + i] = {
            cdByte,
            encodeBool(spell.isUsable),
            encodeBool(spell.inRange),
        }
    end
    for i = 45, 48 do pixels[i] = {0, 0, 0} end
    
    -- Row 6: Spell cooldowns 5-8
    for i = 5, 8 do
        local spell = s[i] or {}
        local cd = spell.cooldownRemaining or 0
        local cdByte = math.min(255, math.floor(cd * 25))
        pixels[44 + i] = {
            cdByte,
            encodeBool(spell.isUsable),
            encodeBool(spell.inRange),
        }
    end
    for i = 53, 56 do pixels[i] = {0, 0, 0} end
    
    -- Row 7: Reserved/future use
    for i = 57, 64 do pixels[i] = {0, 0, 0} end
    
    return pixels
end

--------------------------------------------------------------------------------
-- UI RENDERING
--------------------------------------------------------------------------------

local function createPixelGrid()
    if mainFrame then return end
    
    mainFrame = CreateFrame("Frame", "WoWGymFrame", UIParent)
    mainFrame:SetWidth(CONFIG.gridSize * CONFIG.pixelSize)
    mainFrame:SetHeight(CONFIG.gridSize * CONFIG.pixelSize)
    mainFrame:SetPoint("TOPLEFT", UIParent, "TOPLEFT", CONFIG.anchorX, CONFIG.anchorY)
    mainFrame:SetFrameStrata("TOOLTIP")  -- On top of everything
    
    -- Create pixel textures
    for row = 0, CONFIG.gridSize - 1 do
        for col = 0, CONFIG.gridSize - 1 do
            local idx = row * CONFIG.gridSize + col + 1
            
            local pixel = mainFrame:CreateTexture(nil, "OVERLAY")
            pixel:SetWidth(CONFIG.pixelSize)
            pixel:SetHeight(CONFIG.pixelSize)
            pixel:SetPoint("TOPLEFT", mainFrame, "TOPLEFT", 
                          col * CONFIG.pixelSize, -row * CONFIG.pixelSize)
            pixel:SetColorTexture(0, 0, 0, 1)
            
            pixelFrames[idx] = pixel
        end
    end
    
    -- Border for visibility
    local border = mainFrame:CreateTexture(nil, "BACKGROUND")
    border:SetAllPoints(mainFrame)
    border:SetColorTexture(0.5, 0.5, 0.5, 1)
end

local function updatePixelDisplay()
    local pixels = encodeStateToPixels()
    
    for i, pixel in ipairs(pixelFrames) do
        local color = pixels[i] or {0, 0, 0}
        pixel:SetColorTexture(
            color[1] / 255,
            color[2] / 255,
            color[3] / 255,
            1
        )
    end
end

--------------------------------------------------------------------------------
-- MAIN UPDATE LOOP
--------------------------------------------------------------------------------

local timeSinceLastUpdate = 0

local function onUpdate(self, elapsed)
    timeSinceLastUpdate = timeSinceLastUpdate + elapsed
    
    if timeSinceLastUpdate >= CONFIG.updateInterval then
        updateAllState()
        updatePixelDisplay()
        timeSinceLastUpdate = 0
    end
end

--------------------------------------------------------------------------------
-- SLASH COMMANDS
--------------------------------------------------------------------------------

SLASH_WOWGYM1 = "/wowgym"
SlashCmdList["WOWGYM"] = function(msg)
    local cmd = string.lower(msg or "")
    
    if cmd == "show" then
        if mainFrame then mainFrame:Show() end
        print("|cff00ff00WoWGymAddon:|r Display shown")
        
    elseif cmd == "hide" then
        if mainFrame then mainFrame:Hide() end
        print("|cff00ff00WoWGymAddon:|r Display hidden")
        
    elseif cmd == "debug" then
        print("|cff00ff00WoWGymAddon State:|r")
        print(string.format("  Player: HP=%.1f%%, Power=%.1f%%, Combat=%s",
            state.player.healthPct or 0,
            state.player.powerPct or 0,
            tostring(state.player.inCombat)))
        print(string.format("  Position: Map=(%.2f, %.2f), Facing=%.2f",
            state.player.mapX or 0,
            state.player.mapY or 0,
            state.player.rotation or 0))
        print(string.format("  Target: Exists=%s, HP=%.1f%%, Hostile=%s",
            tostring(state.target.exists),
            state.target.healthPct or 0,
            tostring(state.target.isHostile)))
            
    elseif cmd == "size" then
        print(string.format("|cff00ff00WoWGymAddon:|r Grid is %dx%d pixels (%dx%d screen pixels)",
            CONFIG.gridSize, CONFIG.gridSize,
            CONFIG.gridSize * CONFIG.pixelSize, CONFIG.gridSize * CONFIG.pixelSize))
            
    else
        print("|cff00ff00WoWGymAddon Commands:|r")
        print("  /wowgym show  - Show pixel display")
        print("  /wowgym hide  - Hide pixel display")
        print("  /wowgym debug - Print current state")
        print("  /wowgym size  - Show pixel grid size")
    end
end

--------------------------------------------------------------------------------
-- INITIALIZATION
--------------------------------------------------------------------------------

local function initialize()
    createPixelGrid()
    
    mainFrame:SetScript("OnUpdate", onUpdate)
    
    print("|cff00ff00WoWGymAddon loaded.|r Type /wowgym for commands.")
end

-- Wait for player login before initializing
local eventFrame = CreateFrame("Frame")
eventFrame:RegisterEvent("PLAYER_LOGIN")
eventFrame:SetScript("OnEvent", function(self, event)
    if event == "PLAYER_LOGIN" then
        initialize()
        self:UnregisterEvent("PLAYER_LOGIN")
    end
end)
