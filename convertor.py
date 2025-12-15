#!/usr/bin/env python3
"""
SVG to SWF Converter - Using Inkscape
Requires: Inkscape installed on your system
Converts SVG to SWF by using Inkscape to export PNG, then embedding in SWF
"""

import sys
import os
import struct
import zlib
import subprocess
import tempfile

try:
    from PIL import Image
except ImportError:
    print("Error: Pillow not installed")
    print("Install with: python3 -m pip install pillow")
    sys.exit(1)


class BitStream:
    """Helper class for writing bit-aligned data"""
    def __init__(self):
        self.bits = ''
    
    def write_bits(self, value, num_bits):
        """Write a value using specified number of bits"""
        if value < 0:
            value = (1 << num_bits) + value
        self.bits += format(value & ((1 << num_bits) - 1), f'0{num_bits}b')
    
    def write_signed_bits(self, value, num_bits):
        """Write a signed value"""
        if value < 0:
            value = (1 << num_bits) + value
        self.bits += format(value & ((1 << num_bits) - 1), f'0{num_bits}b')
    
    def align(self):
        """Pad to byte boundary"""
        while len(self.bits) % 8:
            self.bits += '0'
    
    def get_bytes(self):
        """Convert bit string to bytes"""
        self.align()
        result = bytearray()
        for i in range(0, len(self.bits), 8):
            result.append(int(self.bits[i:i+8], 2))
        return bytes(result)


def write_rect(xmin, xmax, ymin, ymax):
    """Write a RECT structure"""
    stream = BitStream()
    
    values = [xmin, xmax, ymin, ymax]
    max_val = max(abs(v) for v in values)
    nbits = max_val.bit_length() + 1 if max_val > 0 else 1
    
    stream.write_bits(nbits, 5)
    for v in values:
        stream.write_signed_bits(v, nbits)
    
    return stream.get_bytes()


def create_swf_header(width, height, frame_rate=24):
    """Create SWF header"""
    header = bytearray()
    header.extend(b'FWS')
    header.append(10)
    header.extend(struct.pack('<I', 0))
    
    frame_rect = write_rect(0, width * 20, 0, height * 20)
    header.extend(frame_rect)
    header.extend(struct.pack('<H', frame_rate << 8))
    header.extend(struct.pack('<H', 1))
    
    return header


def create_tag(tag_type, data):
    """Create a SWF tag"""
    length = len(data)
    
    if length < 63:
        header = struct.pack('<H', (tag_type << 6) | length)
    else:
        header = struct.pack('<H', (tag_type << 6) | 0x3F)
        header += struct.pack('<I', length)
    
    return header + data


def create_set_background_color(r, g, b):
    """Create SetBackgroundColor tag"""
    data = struct.pack('BBB', r, g, b)
    return create_tag(9, data)


def create_define_bits_lossless2(character_id, width, height, pixels):
    """Create DefineBitsLossless2 tag - RGBA bitmap"""
    data = bytearray()
    data.extend(struct.pack('<H', character_id))
    data.append(5)
    data.extend(struct.pack('<HH', width, height))
    
    pixel_data = bytearray()
    for r, g, b, a in pixels:
        pixel_data.extend([a, r, g, b])
    
    compressed = zlib.compress(bytes(pixel_data))
    data.extend(compressed)
    
    return create_tag(36, bytes(data))


def create_place_object2(character_id, depth):
    """Create PlaceObject2 tag"""
    data = bytearray()
    flags = 0x06
    data.append(flags)
    data.extend(struct.pack('<H', depth))
    data.extend(struct.pack('<H', character_id))
    
    stream = BitStream()
    stream.write_bits(0, 1)
    stream.write_bits(0, 1)
    nbits = 1
    stream.write_bits(nbits, 5)
    stream.write_signed_bits(0, nbits)
    stream.write_signed_bits(0, nbits)
    
    data.extend(stream.get_bytes())
    return create_tag(26, bytes(data))


def create_show_frame():
    """Create ShowFrame tag"""
    return create_tag(1, b'')


def create_end():
    """Create End tag"""
    return create_tag(0, b'')


def find_inkscape():
    """Find Inkscape executable"""
    possible_paths = [
    # macOS
    '/Applications/Inkscape.app/Contents/MacOS/inkscape',
    '/opt/homebrew/bin/inkscape',
    # Linux
    '/usr/bin/inkscape',
    '/usr/local/bin/inkscape',
    # Windows
    'C:\Program Files\Inkscape\bin\inkscape.exe',
    'C:\Program Files (x86)\Inkscape\bin\inkscape.exe',
    # Generic PATH
    'inkscape'
]
    
    for path in possible_paths:
        try:
            result = subprocess.run([path, '--version'], 
                                    capture_output=True, 
                                    text=True, 
                                    timeout=5)
            if result.returncode == 0:
                return path
        except (FileNotFoundError, subprocess.TimeoutExpired):
            continue
    
    return None


def svg_to_png_inkscape(svg_file, png_file, width, height):
    """Convert SVG to PNG using Inkscape"""
    inkscape_path = find_inkscape()
    
    if not inkscape_path:
        raise RuntimeError(
            "Inkscape not found. Please install Inkscape:\n"
            "  brew install --cask inkscape\n"
            "Or download from: https://inkscape.org/release/"
        )
    
    print(f"  Using Inkscape: {inkscape_path}")
    
    cmd = [
        inkscape_path,
        svg_file,
        '--export-type=png',
        f'--export-filename={png_file}',
        f'--export-width={width}',
        f'--export-height={height}'
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True)
    
    if result.returncode != 0:
        raise RuntimeError(f"Inkscape export failed: {result.stderr}")
    
    if not os.path.exists(png_file):
        raise RuntimeError("PNG file was not created")


def svg_to_rgba_pixels(svg_file, width, height):
    """Convert SVG to RGBA pixel array"""
    print(f"  Converting SVG to PNG ({width}x{height})...")
    
    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tmp:
        png_file = tmp.name
    
    try:
        svg_to_png_inkscape(svg_file, png_file, width, height)
        
        print(f"  Loading pixel data...")
        img = Image.open(png_file)
        
        if img.mode != 'RGBA':
            img = img.convert('RGBA')
        
        actual_width, actual_height = img.size
        pixels = list(img.getdata())
        
        return actual_width, actual_height, pixels
    
    finally:
        if os.path.exists(png_file):
            os.unlink(png_file)


def convert_svg_to_swf(svg_file, swf_file, width=550, height=400):
    """Convert SVG to SWF"""
    print(f"Converting {os.path.basename(svg_file)} to SWF...")
    
    # Step 1: Rasterize SVG
    img_width, img_height, pixels = svg_to_rgba_pixels(svg_file, width, height)
    
    # Step 2: Build SWF
    print(f"  Creating SWF...")
    
    tags = bytearray()
    tags.extend(create_set_background_color(255, 255, 255))
    tags.extend(create_define_bits_lossless2(1, img_width, img_height, pixels))
    tags.extend(create_place_object2(1, 1))
    tags.extend(create_show_frame())
    tags.extend(create_end())
    
    # Step 3: Write file
    header = create_swf_header(img_width, img_height)
    total_length = len(header) + len(tags)
    header[4:8] = struct.pack('<I', total_length)
    
    with open(swf_file, 'wb') as f:
        f.write(header)
        f.write(tags)
    
    file_size = os.path.getsize(swf_file)
    print(f"✓ Conversion complete!")
    print(f"  Output: {swf_file}")
    print(f"  Size: {img_width}x{img_height} pixels")
    print(f"  File size: {file_size:,} bytes")


def main():
    if len(sys.argv) < 3:
        print("SVG to SWF Converter (using Inkscape)")
        print("\nUsage: python svg2swf.py <input.svg> <output.swf> [width] [height]")
        print("\nExamples:")
        print('  python svg2swf.py "input.svg" "output.swf"')
        print('  python svg2swf.py "input.svg" "output.swf" 800 600')
        print("\nDefault size: 550x400 pixels")
        print("\nRequires: Inkscape (install with: brew install --cask inkscape)")
        sys.exit(1)
    
    svg_file = sys.argv[1]
    swf_file = sys.argv[2]
    width = int(sys.argv[3]) if len(sys.argv) > 3 else 550
    height = int(sys.argv[4]) if len(sys.argv) > 4 else 400
    
    if not os.path.exists(svg_file):
        print(f"Error: File not found: {svg_file}")
        sys.exit(1)
    
    try:
        convert_svg_to_swf(svg_file, swf_file, width, height)
    except Exception as e:
        print(f"\n✗ Error during conversion: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()