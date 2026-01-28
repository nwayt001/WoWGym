#!/usr/bin/env python3
"""
Offset verification script for WoWGym.
Run this to test if your offsets are correct.
"""

import os
import struct

class OffsetTester:
    """Test memory offsets against a running WoW process."""
    
    # Common WotLK 3.3.5a (12340) offsets to test
    # These are the most commonly documented values
    OFFSET_CANDIDATES = {
        "player_base_ptr": [
            0x00CF7C00,  # Most common
            0x00CF8410,  # Alternative
            0x00CF7BF0,  # Another variant
        ],
        "player_guid": [
            0x00CA1238,
            0x00CA1240,
        ],
        "target_guid": [
            0x00BD07B0,
            0x00BD07A8,
        ],
        "client_connection": [
            0x00C79CE0,
            0x00C79CF0,
        ],
    }
    
    def __init__(self):
        self.pid = self._find_wow_pid()
        if not self.pid:
            raise RuntimeError("WoW not found")
        
        self.mem = open(f"/proc/{self.pid}/mem", "rb")
        self.base = self._find_wow_base()
        print(f"WoW PID: {self.pid}")
        print(f"WoW Base: 0x{self.base:X}")
    
    def _find_wow_pid(self):
        for pid_dir in os.listdir("/proc"):
            if not pid_dir.isdigit():
                continue
            try:
                with open(f"/proc/{pid_dir}/cmdline", "r") as f:
                    if "wow" in f.read().lower():
                        return int(pid_dir)
            except:
                continue
        return None
    
    def _find_wow_base(self):
        with open(f"/proc/{self.pid}/maps", "r") as f:
            for line in f:
                if "wow" in line.lower() and ".exe" in line.lower():
                    return int(line.split("-")[0], 16)
        return 0
    
    def read_uint32(self, offset):
        try:
            self.mem.seek(self.base + offset)
            return struct.unpack('<I', self.mem.read(4))[0]
        except:
            return 0
    
    def read_float(self, addr):
        try:
            self.mem.seek(addr)
            return struct.unpack('<f', self.mem.read(4))[0]
        except:
            return 0.0
    
    def test_player_base(self, offset):
        """Test if this offset points to a valid player object."""
        ptr = self.read_uint32(offset)
        if ptr == 0:
            return False, "Null pointer"
        
        # Valid player objects have certain characteristics:
        # - Position values should be reasonable (-20000 to 20000)
        # - Descriptor pointer should be non-null
        
        try:
            # Try reading position (typically at +0x9B8)
            self.mem.seek(ptr + 0x9B8)
            x = struct.unpack('<f', self.mem.read(4))[0]
            y = struct.unpack('<f', self.mem.read(4))[0]
            z = struct.unpack('<f', self.mem.read(4))[0]
            
            # Check if values are reasonable world coordinates
            if -20000 < x < 20000 and -20000 < y < 20000 and -5000 < z < 5000:
                return True, f"Position: ({x:.1f}, {y:.1f}, {z:.1f})"
            else:
                return False, f"Invalid position: ({x}, {y}, {z})"
        except:
            return False, "Read error"
    
    def test_all_candidates(self):
        """Test all candidate offsets and report results."""
        print("\n" + "="*60)
        print("Testing Offset Candidates")
        print("="*60)
        
        working_offsets = {}
        
        for name, candidates in self.OFFSET_CANDIDATES.items():
            print(f"\n{name}:")
            for offset in candidates:
                if name == "player_base_ptr":
                    valid, msg = self.test_player_base(offset)
                    status = "✓" if valid else "✗"
                    print(f"  0x{offset:08X}: {status} {msg}")
                    if valid:
                        working_offsets[name] = offset
                else:
                    # Just check if non-null
                    val = self.read_uint32(offset)
                    print(f"  0x{offset:08X}: value = 0x{val:X}")
        
        return working_offsets
    
    def interactive_search(self):
        """Interactive mode to search for values."""
        print("\n" + "="*60)
        print("Interactive Offset Search")
        print("="*60)
        print("Enter your current in-game health value:")
        
        try:
            target_health = int(input("> "))
        except:
            print("Invalid input")
            return
        
        # Search memory for this value
        print(f"Searching for value {target_health}...")
        
        # Read wow.exe memory region
        found_addrs = []
        
        # Search in likely regions (data sections)
        search_regions = [
            (0x00B00000, 0x00E00000),  # Common data region
        ]
        
        for start, end in search_regions:
            try:
                self.mem.seek(self.base + start)
                data = self.mem.read(end - start)
                
                # Search for 4-byte integer
                target_bytes = struct.pack('<I', target_health)
                pos = 0
                while True:
                    pos = data.find(target_bytes, pos)
                    if pos == -1:
                        break
                    found_addrs.append(self.base + start + pos)
                    pos += 1
            except:
                continue
        
        print(f"Found {len(found_addrs)} matches")
        if found_addrs:
            print("First 10 addresses:")
            for addr in found_addrs[:10]:
                offset = addr - self.base
                print(f"  0x{addr:X} (offset: 0x{offset:X})")
        
        print("\nNow change your health and run again to narrow down.")
    
    def close(self):
        self.mem.close()


def main():
    print("WoW Memory Offset Tester")
    print("========================")
    print("Make sure WoW is running and you're logged into a character.\n")
    
    try:
        tester = OffsetTester()
    except PermissionError:
        print("Permission denied. Try:")
        print("  echo 0 | sudo tee /proc/sys/kernel/yama/ptrace_scope")
        return
    except RuntimeError as e:
        print(f"Error: {e}")
        return
    
    # Test known offsets
    working = tester.test_all_candidates()
    
    if working:
        print("\n" + "="*60)
        print("Working Offsets Found:")
        print("="*60)
        for name, offset in working.items():
            print(f'    "{name}": 0x{offset:08X},')
    
    # Offer interactive search
    print("\n" + "="*60)
    response = input("Run interactive health search? [y/N]: ")
    if response.lower() == 'y':
        tester.interactive_search()
    
    tester.close()


if __name__ == "__main__":
    main()