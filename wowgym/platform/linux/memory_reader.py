"""
Memory reading for WoW running under Wine on Linux.

Accesses the Wine process memory via /proc/[pid]/mem to extract
game state that isn't visible on screen.

IMPORTANT: Memory offsets are for WotLK 3.3.5a (build 12340).
Different client versions will have different offsets.
You may need to use pattern scanning or Cheat Engine to verify.

Permission Requirements:
    Option 1: Run as root (not recommended for development)
    Option 2: Disable ptrace restrictions:
        echo 0 | sudo tee /proc/sys/kernel/yama/ptrace_scope
    Option 3: Use CAP_SYS_PTRACE capability
"""

import os
import struct
from typing import Optional, Dict, Any, List, Tuple
import re


class LinuxWineMemoryReader:
    """
    Read WoW memory from Wine process on Linux.
    
    Usage:
        reader = LinuxWineMemoryReader()
        player = reader.get_player_state()
        print(f"Health: {player['health']}/{player['max_health']}")
        enemies = reader.get_nearby_enemies()
        reader.close()
    
    Note: Memory offsets are specific to WotLK 3.3.5a (build 12340).
    """
    
    # =========================================================================
    # MEMORY OFFSETS FOR WOTLK 3.3.5A (BUILD 12340)
    # =========================================================================
    # These offsets are relative to the wow.exe module base address.
    # VERIFY THESE FOR YOUR SPECIFIC CLIENT - they may vary!
    #
    # Common sources for WotLK offsets:
    # - WowFool forums
    # - OwnedCore
    # - GitHub projects (mangosbot, etc.)
    # =========================================================================
    
    OFFSETS = {
        # Static pointers
        "player_base_ptr": 0x00CF7C00,      # Pointer to local player object
        "player_guid": 0x00CA1238,          # Local player GUID
        "target_guid": 0x00BD07B0,          # Current target GUID
        "mouseover_guid": 0x00BD07A0,       # Mouseover target GUID
        "object_manager_ptr": 0x00BD07A8,   # Object manager
        "client_connection": 0x00C79CE0,    # Client connection for obj manager
        "camera_ptr": 0x00B7436C,           # Camera object
        
        # Game state
        "game_state": 0x00B6A9E0,           # 0=not in game
        "in_game_flag": 0x00BD07A4,
        
        # Names
        "name_cache": 0x00C5D938,           # Name cache for GUIDs
    }
    
    # Object field offsets (from object base address)
    OBJECT_FIELDS = {
        "guid": 0x0,
        "type": 0x14,
        "descriptor_ptr": 0x8,
        "next_object": 0x3C,
    }
    
    # Unit-specific fields (for players and NPCs)
    UNIT_FIELDS = {
        "pos_x": 0x9B8,
        "pos_y": 0x9BC,
        "pos_z": 0x9C0,
        "rotation": 0x9C4,
        "movement_flags": 0xA20,
        "movement_flags2": 0xA24,
        "pitch": 0x9C8,
        "speed_current": 0xA34,
    }
    
    # Descriptor offsets (from descriptor pointer)
    # These contain the actual stats like health, mana, etc.
    UNIT_DESCRIPTORS = {
        "health": 0x58,
        "max_health": 0x70,
        "power1": 0x5C,         # Mana/Rage/Energy depending on class
        "max_power1": 0x74,
        "power2": 0x60,
        "max_power2": 0x78,
        "power3": 0x64,
        "max_power3": 0x7C,
        "power4": 0x68,
        "max_power4": 0x80,
        "level": 0xD8,
        "faction": 0x8C,
        "display_id": 0x90,
        "native_display_id": 0x94,
        "mount_display_id": 0x98,
        "flags": 0xB8,
        "flags2": 0xBC,
        "npc_flags": 0xE0,
        "unit_flags": 0xEC,
        "dynamic_flags": 0x240,
        "combat_reach": 0x2B0,
        "bounding_radius": 0x2AC,
        "target_guid": 0x48,
        "channel_spell": 0x240,
    }
    
    # Object type IDs
    OBJECT_TYPES = {
        0: "Object",
        1: "Item",
        2: "Container",
        3: "Unit",        # NPCs, mobs
        4: "Player",
        5: "GameObject",
        6: "DynamicObject",
        7: "Corpse",
    }
    
    def __init__(self, process_name: str = "WoW.exe"):
        """
        Initialize memory reader.
        
        Args:
            process_name: Name of the WoW process
        
        Raises:
            RuntimeError: If process not found
            PermissionError: If memory access denied
        """
        self.process_name = process_name
        self.pid: Optional[int] = None
        self._mem_file = None
        self._maps: List[Tuple[int, int, str]] = []
        self.wow_base: int = 0
        
        self._attach()
    
    def _attach(self):
        """Find and attach to WoW process"""
        self.pid = self._find_wow_pid()
        if self.pid is None:
            raise RuntimeError(
                f"Could not find process: {self.process_name}\n"
                f"Is WoW running under Wine?"
            )
        
        # Parse memory maps
        self._parse_maps()
        
        # Find wow.exe base address in Wine's memory
        for start, end, name in self._maps:
            if "wow.exe" in name.lower() or "wow-64.exe" in name.lower():
                self.wow_base = start
                break
        
        if self.wow_base == 0:
            # Try looking for the main executable region
            for start, end, name in self._maps:
                if name and ".exe" in name.lower():
                    self.wow_base = start
                    break
        
        if self.wow_base == 0:
            print("Warning: Could not find wow.exe base address")
            print("Available mapped regions:")
            for start, end, name in self._maps[:20]:
                print(f"  0x{start:016X} - 0x{end:016X}: {name}")
        
        # Open memory file
        try:
            self._mem_file = open(f"/proc/{self.pid}/mem", "rb")
        except PermissionError:
            raise PermissionError(
                "Cannot read process memory. Options:\n"
                "  1. Run as root (not recommended)\n"
                "  2. Disable ptrace_scope:\n"
                "     echo 0 | sudo tee /proc/sys/kernel/yama/ptrace_scope\n"
                "  3. Grant CAP_SYS_PTRACE to Python"
            )
    
    def _find_wow_pid(self) -> Optional[int]:
        """Find WoW process ID among running processes"""
        for pid_dir in os.listdir("/proc"):
            if not pid_dir.isdigit():
                continue
            
            pid = int(pid_dir)
            
            try:
                # Check process command line
                with open(f"/proc/{pid}/cmdline", "r") as f:
                    cmdline = f.read().lower()
                    
                # Look for wow.exe in Wine process
                if "wow.exe" in cmdline or "wow-64.exe" in cmdline:
                    return pid
                
                # Also check the comm file
                with open(f"/proc/{pid}/comm", "r") as f:
                    comm = f.read().strip().lower()
                    if "wow" in comm:
                        return pid
                        
            except (FileNotFoundError, PermissionError):
                continue
        
        return None
    
    def _parse_maps(self):
        """Parse /proc/[pid]/maps for memory regions"""
        self._maps = []
        
        try:
            with open(f"/proc/{self.pid}/maps", "r") as f:
                for line in f:
                    parts = line.split()
                    if len(parts) < 2:
                        continue
                    
                    addr_range = parts[0]
                    perms = parts[1]
                    pathname = parts[-1] if len(parts) >= 6 else ""
                    
                    # Only care about readable regions
                    if 'r' not in perms:
                        continue
                    
                    try:
                        start_str, end_str = addr_range.split('-')
                        start = int(start_str, 16)
                        end = int(end_str, 16)
                        self._maps.append((start, end, pathname))
                    except ValueError:
                        continue
                        
        except Exception as e:
            print(f"Error parsing maps: {e}")
    
    def _read(self, address: int, size: int) -> bytes:
        """Read bytes from process memory"""
        try:
            self._mem_file.seek(address)
            return self._mem_file.read(size)
        except (OSError, ValueError) as e:
            # Return zeros on read failure
            return b'\x00' * size
    
    def read_uint32(self, address: int) -> int:
        """Read unsigned 32-bit integer"""
        data = self._read(address, 4)
        return struct.unpack('<I', data)[0]
    
    def read_int32(self, address: int) -> int:
        """Read signed 32-bit integer"""
        data = self._read(address, 4)
        return struct.unpack('<i', data)[0]
    
    def read_uint64(self, address: int) -> int:
        """Read unsigned 64-bit integer"""
        data = self._read(address, 8)
        return struct.unpack('<Q', data)[0]
    
    def read_float(self, address: int) -> float:
        """Read 32-bit float"""
        data = self._read(address, 4)
        return struct.unpack('<f', data)[0]
    
    def read_double(self, address: int) -> float:
        """Read 64-bit double"""
        data = self._read(address, 8)
        return struct.unpack('<d', data)[0]
    
    def read_string(self, address: int, max_len: int = 256) -> str:
        """Read null-terminated string"""
        data = self._read(address, max_len)
        null_idx = data.find(b'\x00')
        if null_idx >= 0:
            data = data[:null_idx]
        return data.decode('utf-8', errors='ignore')
    
    def _abs(self, offset: int) -> int:
        """
        Convert offset to absolute address.

        Note: WotLK offsets are typically absolute Windows addresses
        (assuming 0x400000 base), so we use them directly.
        """
        return offset
    
    def get_player_base(self) -> int:
        """Get player object base address"""
        ptr_addr = self._abs(self.OFFSETS["player_base_ptr"])
        return self.read_uint32(ptr_addr)
    
    def get_player_guid(self) -> int:
        """Get player GUID"""
        return self.read_uint64(self._abs(self.OFFSETS["player_guid"]))
    
    def get_target_guid(self) -> int:
        """Get current target GUID"""
        return self.read_uint64(self._abs(self.OFFSETS["target_guid"]))
    
    def is_in_game(self) -> bool:
        """Check if player is in the game world"""
        return self.get_player_base() != 0
    
    def get_player_state(self) -> Dict[str, Any]:
        """
        Get comprehensive player state.
        
        Returns:
            Dict with keys: guid, position, rotation, health, max_health,
            mana, max_mana, level, in_combat, movement_flags
        """
        player_base = self.get_player_base()
        if player_base == 0:
            return {"error": "Not in game"}
        
        # Get descriptor pointer for stats
        desc_ptr = self.read_uint32(player_base + self.OBJECT_FIELDS["descriptor_ptr"])
        
        # Read position
        pos_x = self.read_float(player_base + self.UNIT_FIELDS["pos_x"])
        pos_y = self.read_float(player_base + self.UNIT_FIELDS["pos_y"])
        pos_z = self.read_float(player_base + self.UNIT_FIELDS["pos_z"])
        rotation = self.read_float(player_base + self.UNIT_FIELDS["rotation"])
        
        # Read stats from descriptor
        health = self.read_uint32(desc_ptr + self.UNIT_DESCRIPTORS["health"])
        max_health = self.read_uint32(desc_ptr + self.UNIT_DESCRIPTORS["max_health"])
        mana = self.read_uint32(desc_ptr + self.UNIT_DESCRIPTORS["power1"])
        max_mana = self.read_uint32(desc_ptr + self.UNIT_DESCRIPTORS["max_power1"])
        level = self.read_uint32(desc_ptr + self.UNIT_DESCRIPTORS["level"])
        
        # Movement flags indicate combat and movement state
        move_flags = self.read_uint32(player_base + self.UNIT_FIELDS["movement_flags"])
        
        # Unit flags can indicate combat
        unit_flags = self.read_uint32(desc_ptr + self.UNIT_DESCRIPTORS["unit_flags"])
        in_combat = bool(unit_flags & 0x00080000)  # UNIT_FLAG_IN_COMBAT
        
        return {
            "guid": self.get_player_guid(),
            "position": (pos_x, pos_y, pos_z),
            "rotation": rotation,
            "health": health,
            "max_health": max_health,
            "mana": mana,
            "max_mana": max_mana,
            "level": level,
            "movement_flags": move_flags,
            "in_combat": in_combat,
        }
    
    def _get_object_manager(self) -> Tuple[int, int]:
        """
        Get object manager base and first object pointer.
        
        Returns:
            (object_manager_base, first_object_ptr)
        """
        # Method 1: Via client connection
        client_conn = self.read_uint32(self._abs(self.OFFSETS["client_connection"]))
        if client_conn == 0:
            return (0, 0)
        
        # Object manager offset from client connection
        obj_mgr = self.read_uint32(client_conn + 0x2ED0)
        if obj_mgr == 0:
            return (0, 0)
        
        # First object in the list
        first_obj = self.read_uint32(obj_mgr + 0xAC)
        
        return (obj_mgr, first_obj)
    
    def iterate_objects(self, max_objects: int = 500) -> List[Dict[str, Any]]:
        """
        Iterate through all objects in the game world.
        
        Args:
            max_objects: Maximum number of objects to return
        
        Returns:
            List of object dicts with type, guid, position, etc.
        """
        objects = []
        obj_mgr, current = self._get_object_manager()
        
        if current == 0:
            return objects
        
        visited = set()
        count = 0
        
        while current != 0 and current not in visited and count < max_objects:
            visited.add(current)
            count += 1
            
            # Read basic object info
            guid = self.read_uint64(current + self.OBJECT_FIELDS["guid"])
            obj_type = self.read_uint32(current + self.OBJECT_FIELDS["type"])
            
            obj_data = {
                "address": current,
                "guid": guid,
                "type_id": obj_type,
                "type": self.OBJECT_TYPES.get(obj_type, f"Unknown({obj_type})"),
            }
            
            # For units (NPCs and players), get additional info
            if obj_type in (3, 4):  # Unit or Player
                desc_ptr = self.read_uint32(current + self.OBJECT_FIELDS["descriptor_ptr"])
                
                if desc_ptr != 0:
                    obj_data["position"] = (
                        self.read_float(current + self.UNIT_FIELDS["pos_x"]),
                        self.read_float(current + self.UNIT_FIELDS["pos_y"]),
                        self.read_float(current + self.UNIT_FIELDS["pos_z"]),
                    )
                    obj_data["health"] = self.read_uint32(desc_ptr + self.UNIT_DESCRIPTORS["health"])
                    obj_data["max_health"] = self.read_uint32(desc_ptr + self.UNIT_DESCRIPTORS["max_health"])
                    obj_data["level"] = self.read_uint32(desc_ptr + self.UNIT_DESCRIPTORS["level"])
                    obj_data["faction"] = self.read_uint32(desc_ptr + self.UNIT_DESCRIPTORS["faction"])
            
            objects.append(obj_data)
            
            # Get next object in linked list
            current = self.read_uint32(current + self.OBJECT_FIELDS["next_object"])
        
        return objects
    
    def get_target_state(self) -> Dict[str, Any]:
        """
        Get current target's state.
        
        Returns:
            Dict with exists, guid, health, max_health, distance, etc.
        """
        target_guid = self.get_target_guid()
        
        if target_guid == 0:
            return {
                "exists": False,
                "health": 0,
                "max_health": 1,
                "distance": 0,
            }
        
        # Find target in object list
        for obj in self.iterate_objects():
            if obj["guid"] == target_guid:
                # Calculate distance from player
                player = self.get_player_state()
                if "position" in obj and "position" in player:
                    px, py, pz = player["position"]
                    tx, ty, tz = obj["position"]
                    distance = ((px-tx)**2 + (py-ty)**2 + (pz-tz)**2) ** 0.5
                else:
                    distance = 0
                
                return {
                    "exists": True,
                    "guid": target_guid,
                    "health": obj.get("health", 0),
                    "max_health": obj.get("max_health", 1),
                    "level": obj.get("level", 0),
                    "distance": distance,
                    "position": obj.get("position", (0, 0, 0)),
                    "is_hostile": True,  # Would need faction check
                }
        
        return {"exists": False}
    
    def get_nearby_enemies(self, max_distance: float = 50.0) -> List[Dict[str, Any]]:
        """
        Get list of nearby enemy units.
        
        Args:
            max_distance: Maximum distance to consider
        
        Returns:
            List of enemy dicts sorted by distance
        """
        player = self.get_player_state()
        if "error" in player:
            return []
        
        player_pos = player["position"]
        enemies = []
        
        for obj in self.iterate_objects():
            # Only consider NPCs (type 3)
            if obj["type_id"] != 3:
                continue
            
            if "position" not in obj:
                continue
            
            # Calculate distance
            ox, oy, oz = obj["position"]
            px, py, pz = player_pos
            distance = ((ox-px)**2 + (oy-py)**2 + (oz-pz)**2) ** 0.5
            
            if distance <= max_distance and obj.get("health", 0) > 0:
                obj["distance"] = distance
                enemies.append(obj)
        
        # Sort by distance
        enemies.sort(key=lambda x: x["distance"])
        return enemies
    
    def close(self):
        """Clean up resources"""
        if self._mem_file:
            self._mem_file.close()
            self._mem_file = None
    
    def __del__(self):
        self.close()


def test_memory_reader():
    """Test memory reader functionality"""
    print("Testing WoW memory reader...")
    print("Make sure WoW is running under Wine!")
    print()
    
    try:
        reader = LinuxWineMemoryReader()
        print(f"Found WoW process: PID {reader.pid}")
        print(f"WoW base address: 0x{reader.wow_base:X}")
        print()
        
        # Test player state
        player = reader.get_player_state()
        if "error" in player:
            print(f"Error: {player['error']}")
        else:
            print("Player State:")
            print(f"  Position: {player['position']}")
            print(f"  Rotation: {player['rotation']:.2f}")
            print(f"  Health: {player['health']}/{player['max_health']}")
            print(f"  Mana: {player['mana']}/{player['max_mana']}")
            print(f"  Level: {player['level']}")
            print(f"  In Combat: {player['in_combat']}")
        print()
        
        # Test target
        target = reader.get_target_state()
        print("Target State:")
        print(f"  Exists: {target['exists']}")
        if target['exists']:
            print(f"  Health: {target['health']}/{target['max_health']}")
            print(f"  Distance: {target['distance']:.1f}")
        print()
        
        # Test nearby enemies
        enemies = reader.get_nearby_enemies(100)
        print(f"Nearby Enemies ({len(enemies)}):")
        for enemy in enemies[:5]:
            print(f"  - Level {enemy.get('level', '?')} at distance {enemy['distance']:.1f}")
        
        reader.close()
        print("\nMemory reader test complete!")
        return True
        
    except Exception as e:
        print(f"Memory reader test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    test_memory_reader()
