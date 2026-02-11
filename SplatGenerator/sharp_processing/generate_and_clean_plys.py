#!/usr/bin/env python3
"""
Complete workflow: Generate PLYs with ml-sharp and clean them for Unity
Automatically stops after first pass to avoid reprocessing
Usage: python generate_and_clean_plys.py
"""

import subprocess
import sys
import time
from pathlib import Path
import threading

def clean_ply_file(input_path, output_path):
    """
    Read ml-sharp PLY and write Unity-compatible PLY with only vertex data
    """
    with open(input_path, 'rb') as f:
        # Read header
        header_lines = []
        while True:
            line = f.readline().decode('ascii').strip()
            header_lines.append(line)
            if line == 'end_header':
                break
        
        # Parse header to find vertex count and properties
        vertex_count = 0
        vertex_properties = []
        vertex_bytes_per_element = 0
        in_vertex_section = False
        
        for line in header_lines:
            if line.startswith('element vertex'):
                vertex_count = int(line.split()[-1])
                in_vertex_section = True
            elif line.startswith('element '):
                in_vertex_section = False
            elif in_vertex_section and line.startswith('property'):
                parts = line.split()
                prop_type = parts[1]
                prop_name = parts[2]
                vertex_properties.append((prop_type, prop_name))
                
                # Calculate byte size
                if prop_type == 'float':
                    vertex_bytes_per_element += 4
                elif prop_type == 'double':
                    vertex_bytes_per_element += 8
                elif prop_type == 'uchar':
                    vertex_bytes_per_element += 1
                elif prop_type == 'uint':
                    vertex_bytes_per_element += 4
        
        # Read ONLY the vertex data
        vertex_data_size = vertex_count * vertex_bytes_per_element
        vertex_data = f.read(vertex_data_size)
    
    # Write clean PLY file
    with open(output_path, 'wb') as f:
        f.write(b'ply\n')
        f.write(b'format binary_little_endian 1.0\n')
        f.write(f'element vertex {vertex_count}\n'.encode('ascii'))
        
        for prop_type, prop_name in vertex_properties:
            f.write(f'property {prop_type} {prop_name}\n'.encode('ascii'))
        
        f.write(b'end_header\n')
        f.write(vertex_data)
    
    return vertex_count

def run_mlsharp_with_auto_stop(input_dir, output_dir):
    """
    Run ml-sharp and automatically stop after first pass completes
    """
    # Get list of input images to know when we're done
    image_extensions = {'.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.webp'}
    images = sorted([f.name for f in input_dir.iterdir() if f.suffix.lower() in image_extensions])
    
    if not images:
        print("ERROR: No images found!")
        return False
    
    total_images = len(images)
    first_image = images[0]
    last_image = images[-1]
    
    print(f"  Images to process: {total_images}")
    print(f"  First: {first_image}")
    print(f"  Last:  {last_image}")
    print(f"\n  Will auto-stop when it starts processing {first_image} again...")
    print("-" * 70)
    
    # Start ml-sharp process
    cmd = ["sharp", "predict", "-i", str(input_dir), "-o", str(output_dir)]
    
    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
        bufsize=1
    )
    
    processed_files = set()
    processing_count = 0
    last_file = None
    first_pass_complete = False
    
    try:
        for line in process.stdout:
            # Print the line
            print(line.rstrip())
            
            # Check if we're processing a file
            if "Processing input_images" in line or "Processing input_images\\" in line:
                # Extract filename from line
                if "\\" in line:
                    filename = line.split("\\")[-1].strip()
                elif "/" in line:
                    filename = line.split("/")[-1].strip()
                else:
                    continue
                
                # Track what we've processed
                if filename in processed_files:
                    # We've seen this file before - second pass started!
                    print("\n" + "!" * 70)
                    print(f"! DETECTED SECOND PASS: {filename} is being reprocessed")
                    print(f"! First pass complete! Stopping ml-sharp...")
                    print("!" * 70)
                    process.terminate()
                    time.sleep(2)  # Give it time to cleanup
                    if process.poll() is None:
                        process.kill()  # Force kill if needed
                    break
                else:
                    processed_files.add(filename)
                    processing_count += 1
                    last_file = filename
                    
                    # Show progress
                    if processing_count % 10 == 0 or processing_count == total_images:
                        print(f"  → Progress: {processing_count}/{total_images} files processed")
        
        # Wait for process to finish
        process.wait()
        
    except KeyboardInterrupt:
        print("\n\nInterrupted by user!")
        process.terminate()
        time.sleep(1)
        if process.poll() is None:
            process.kill()
        return False
    
    print(f"\n✓ ml-sharp completed! Processed {processing_count} images")
    return True

def main():
    print("=" * 70)
    print("ML-SHARP → UNITY: Complete PLY Generation & Cleaning Workflow")
    print("=" * 70)
    
    # Define paths
    input_dir = Path("input_images")
    output_dir_raw = Path("output_plys")
    output_dir_clean = Path("output_plys_unity")
    
    # STEP 1: Generate PLYs with ml-sharp (auto-stop after first pass)
    print("\n[STEP 1/2] Generating PLYs with ml-sharp...")
    print("-" * 70)
    
    success = run_mlsharp_with_auto_stop(input_dir, output_dir_raw)
    
    if not success:
        print("\nERROR: ml-sharp generation failed or was cancelled")
        sys.exit(1)
    
    # Wait a moment for file writes to finish
    print("\nWaiting for file writes to complete...")
    time.sleep(3)
    
    # STEP 2: Clean PLYs for Unity
    print("\n[STEP 2/2] Cleaning PLYs for Unity compatibility...")
    print("-" * 70)
    
    # Find generated PLY files
    ply_files = sorted(output_dir_raw.glob("*.ply"))
    
    if not ply_files:
        print("ERROR: No PLY files found in output_plys")
        sys.exit(1)
    
    print(f"Cleaning {len(ply_files)} PLY files...")
    
    clean_success = 0
    clean_failed = 0
    
    for i, ply_file in enumerate(ply_files, 1):
        output_file = output_dir_clean / ply_file.name
        
        try:
            vertex_count = clean_ply_file(ply_file, output_file)
            clean_success += 1
            
            # Show progress
            if len(ply_files) <= 20 or i % 25 == 0 or i == len(ply_files):
                print(f"  [{i}/{len(ply_files)}] ✓ {ply_file.name} ({vertex_count:,} vertices)")
        except Exception as e:
            clean_failed += 1
            print(f"  [{i}/{len(ply_files)}] ✗ {ply_file.name} - Error: {e}")
    
    print("-" * 70)
    print(f"✓ Cleaning complete! Success: {clean_success}, Failed: {clean_failed}")
    
    # Final summary
    print("\n" + "=" * 70)
    print("🎉 COMPLETE WORKFLOW FINISHED!")
    print("=" * 70)
    print(f"Unity-ready PLY files: {output_dir_clean.absolute()}")
    print(f"Total files: {clean_success}")
    print(f"\nNext steps:")
    print(f"  1. Copy PLYs to Unity StreamingAssets:")
    print(f"     xcopy output_plys_unity\\*.ply \"YourUnityProject\\Assets\\StreamingAssets\\PLYBatches\\lake\\\" /Y")
    print(f"\n  2. In Unity: Tools → Gaussian Splats → BATCH Convert PLY Folder")
    print(f"     - Input: Assets/StreamingAssets/PLYBatches/lake")
    print(f"     - Output: Assets/GaussianAssets/lake")
    print(f"     - Quality: Medium")
    print(f"     - Click: START BATCH CONVERSION")
    print(f"\n  3. Set up sequence player and press Play!")
    print("=" * 70)

if __name__ == "__main__":
    main()