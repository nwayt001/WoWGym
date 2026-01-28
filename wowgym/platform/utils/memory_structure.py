#!/usr/bin/env python3
"""
Structure dumper - once you have a base address, dump and analyze it.
"""

import struct
import os

class StructureDumper:
    def __init__(self):
        self.pid = self._find_wow()
        self.mem = open(f"/proc/{self.pid}/mem", "rb")
        self.base = self._find_base()
        print(f"WoW PID: {self.pid}, Base: 0x{self.base:X}")
    
    def _find_wow(self):
        for p in os.listdir("/proc"):
            if p.isdigit():
                try:
                    with open(f"/proc/{p}/cmdline") as f:
                        if "wow" in f.read().lower():
                            return int(p)
                except: pass
        raise RuntimeError("WoW not found")
    
    def _find_base(self):
        with open(f"/proc/{self.pid}/maps") as f:
            for line in f:
                if "wow" in line.lower() and "r-x" in line:
                    return int(line.split("-")[0], 16)
        return 0
    
    def read_at(self, addr, size):
        try:
            self.mem.seek(addr)
            return self.mem.read(size)
        except:
            return b'\x00' * size
    
    def read_uint32(self, addr):
        return struct.unpack('<I', self.read_at(addr, 4))[0]
    
    def read_float(self, addr):
        return struct.unpack('<f', self.read_at(addr, 4))[0]
    
    def dump_as_uint32(self, base_addr, count=100):
        """Dump memory as uint32 values with offsets."""
        print(f"\nDumping {count} uint32 values from 0x{base_addr:X}:")
        print("-" * 70)
        
        for i in range(count):
            offset = i * 4
            addr = base_addr + offset
            val = self.read_uint32(addr)
            
            # Flag interesting values
            flags = []
            if 1 < val < 200:
                flags.append("small")  # Could be level, combo points
            if 100 < val < 100000:
                flags.append("health?")  # Could be health/mana
            if val == 0:
                flags.append("zero")
            
            flag_str = f"  <- {', '.join(flags)}" if flags else ""
            print(f"  +0x{offset:04X}: {val:10} (0x{val:08X}){flag_str}")
    
    def dump_as_float(self, base_addr, count=50):
        """Dump memory as float values - good for position."""
        print(f"\nDumping {count} floats from 0x{base_addr:X}:")
        print("-" * 70)
        
        for i in range(count):
            offset = i * 4
            addr = base_addr + offset
            val = self.read_float(addr)
            
            # Flag values that look like coordinates
            flags = []
            if -20000 < val < 20000 and val != 0:
                flags.append("COORDINATE?")
            if 0 < val < 7:  # 0 to 2*pi
                flags.append("rotation?")
            
            flag_str = f"  <- {', '.join(flags)}" if flags else ""
            print(f"  +0x{offset:04X}: {val:15.4f}{flag_str}")
    
    def analyze_descriptor(self, descriptor_addr):
        """
        Analyze a player descriptor structure.
        Compare these values with what you see in-game!
        """
        print(f"\n{'='*70}")
        print(f"PLAYER DESCRIPTOR ANALYSIS @ 0x{descriptor_addr:X}")
        print(f"{'='*70}")
        print("\nOpen your character panel in-game and compare these values!\n")
        
        # Known typical offsets for WotLK descriptors
        # These might be slightly different for your build
        candidates = [
            (0x58, "Health (typical)"),
            (0x5C, "Power1/Mana (typical)"),
            (0x60, "Power2/Rage (typical)"),
            (0x64, "Power3 (typical)"),
            (0x68, "Power4/Energy (typical)"),
            (0x70, "Max Health (typical)"),
            (0x74, "Max Power1 (typical)"),
            (0xD8, "Level (typical)"),
            (0x1D0, "Ammo region start"),
            (0x1D4, "Ammo region"),
            (0x1D8, "Ammo region"),
            (0x1DC, "Ammo region"),
            (0x1E0, "Ammo region end"),
        ]
        
        print("Checking known offset candidates:")
        print("-" * 70)
        for offset, name in candidates:
            val = self.read_uint32(descriptor_addr + offset)
            print(f"  +0x{offset:04X} ({name:25}): {val:10}")
        
        # Full dump of first part of descriptor
        print("\n\nFull dump (first 256 bytes as uint32):")
        self.dump_as_uint32(descriptor_addr, 64)
    
    def analyze_player_object(self, player_base):
        """
        Analyze a player object structure.
        """
        print(f"\n{'='*70}")
        print(f"PLAYER OBJECT ANALYSIS @ 0x{player_base:X}")
        print(f"{'='*70}")
        
        # Get descriptor pointer first
        desc_ptr = self.read_uint32(player_base + 0x8)
        print(f"\nDescriptor pointer (+0x8): 0x{desc_ptr:X}")
        
        # Check position area (typically around +0x9B8)
        print("\nSearching for position (floats in coordinate range):")
        print("-" * 70)
        
        # Scan a range where position typically is
        for offset in range(0x900, 0xA00, 4):
            val = self.read_float(player_base + offset)
            if -20000 < val < 20000 and abs(val) > 1:
                print(f"  +0x{offset:04X}: {val:12.4f}  <- POSSIBLE COORDINATE")
        
        # Now analyze descriptor
        if desc_ptr > 0x10000:  # Sanity check
            self.analyze_descriptor(desc_ptr)
    
    def find_player_from_descriptor_field(self, field_addr, field_offset_in_desc):
        """
        Given an address of a field (like ammo) and its offset within descriptor,
        work backwards to find player base.
        
        field_addr: The actual memory address of your ammo
        field_offset_in_desc: The offset you saw in the assembly (e.g., 0x1D8)
        """
        # Calculate descriptor base
        descriptor_base = field_addr - field_offset_in_desc
        print(f"Descriptor base: 0x{descriptor_base:X}")
        
        # Now search for what points to this descriptor
        # The player object has descriptor pointer at +0x8
        # So we search for (descriptor_base) in memory
        
        print(f"\nSearching for pointers to descriptor (0x{descriptor_base:X})...")
        
        target = struct.pack('<I', descriptor_base)
        
        # Search in likely memory range
        found = []
        for region_start in range(0x00A00000, 0x01000000, 0x100000):
            try:
                data = self.read_at(self.base + region_start, 0x100000)
                pos = 0
                while True:
                    pos = data.find(target, pos)
                    if pos == -1:
                        break
                    addr = self.base + region_start + pos
                    found.append(addr)
                    pos += 1
            except:
                continue
        
        print(f"Found {len(found)} pointers to descriptor")
        
        # The player object has descriptor at +0x8
        # So player_base = pointer_location - 0x8
        for ptr_addr in found[:10]:
            possible_player_base = ptr_addr - 0x8
            print(f"\n  Pointer at 0x{ptr_addr:X}")
            print(f"  Possible player base: 0x{possible_player_base:X}")
            
            # Verify by checking if position looks valid
            try:
                x = self.read_float(possible_player_base + 0x9B8)
                y = self.read_float(possible_player_base + 0x9BC)
                z = self.read_float(possible_player_base + 0x9C0)
                
                if -20000 < x < 20000 and -20000 < y < 20000:
                    print(f"  ✓ Position looks valid: ({x:.1f}, {y:.1f}, {z:.1f})")
                    print(f"\n  >>> LIKELY PLAYER BASE: 0x{possible_player_base:X}")
                    
                    # Now find what static pointer points here
                    self.find_static_pointer(possible_player_base)
                    return possible_player_base
            except:
                pass
        
        return None
    
    def find_static_pointer(self, player_base):
        """Find the static pointer that points to player base."""
        print(f"\nSearching for static pointer to player base 0x{player_base:X}...")
        
        target = struct.pack('<I', player_base)
        
        # Static pointers are typically in the .data section
        # Usually between 0x00B00000 and 0x00E00000 relative to base
        
        for region_start in [0x00B00000, 0x00C00000, 0x00D00000]:
            try:
                data = self.read_at(self.base + region_start, 0x100000)
                pos = 0
                while True:
                    pos = data.find(target, pos)
                    if pos == -1:
                        break
                    
                    offset = region_start + pos
                    print(f"  Found at offset 0x{offset:08X}")
                    pos += 1
            except:
                continue
    
    def close(self):
        self.mem.close()


def main():
    print("="*70)
    print("WoW Structure Dumper")
    print("="*70)
    
    dumper = StructureDumper()
    
    print("\nYou found the ammo address in PINCE.")
    print("Enter the ADDRESS (in hex, e.g., 0x1A5F31D8):")
    
    try:
        ammo_addr_str = input("> ").strip()
        ammo_addr = int(ammo_addr_str, 16)
    except:
        print("Invalid address")
        return
    
    print("\nWhat OFFSET did you see in the assembly instruction?")
    print("(e.g., if you saw 'mov eax, [esi+0x1D8]', enter 0x1D8)")
    print("If you don't know yet, enter 0 to just dump around the address:")
    
    try:
        offset_str = input("> ").strip()
        offset = int(offset_str, 16) if offset_str != "0" else 0
    except:
        offset = 0
    
    if offset > 0:
        # Work backwards from known field
        player_base = dumper.find_player_from_descriptor_field(ammo_addr, offset)
        
        if player_base:
            print("\n" + "="*70)
            print("SUCCESS! Now analyzing player structure...")
            print("="*70)
            dumper.analyze_player_object(player_base)
    else:
        # Just dump around the address
        print("\nDumping memory around your ammo address...")
        print("Compare these values with your in-game stats!\n")
        
        # Assume ammo is in descriptor, dump the area
        # Descriptors are usually 0x400-0x600 bytes
        start = ammo_addr - 0x200  # Go back a bit
        dumper.dump_as_uint32(start, 200)
    
    dumper.close()


if __name__ == "__main__":
    main()