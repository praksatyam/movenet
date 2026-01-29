#!/usr/bin/env python3

import cv2
import time
import threading
import json
import numpy as np
from multiprocessing import shared_memory
import asyncio
import websockets
import sys
import signal
import os

from pose_detection import PoseDetector, PostureAnalyzer, KEYPOINT_NAMES

def load_config():
    """Load configuration from ROBOT_CONFIG environment variable"""
    config_path = os.environ.get('ROBOT_CONFIG')
    if not config_path:
        raise ValueError("ROBOT_CONFIG environment variable not set")
    
    with open(config_path, 'r') as f:
        return json.load(f)

# Broadcast every frame for lowest latency (set to 1)
BROADCAST_EVERY_N_FRAMES = 1

HOST = '0.0.0.0'
PORT = 5001
MAX_CLIENTS = 10
connected_clients = set()

async def handle_client(websocket):
    client_id = f"{websocket.remote_address[0]}:{websocket.remote_address[1]}"
    connected_clients.add(websocket)
    print(f"✓ Client connected: {client_id} (Total: {len(connected_clients)})")
    
    try:
        async for message in websocket:
            pass
    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        connected_clients.discard(websocket)
        print(f"✗ Client disconnected: {client_id} (Total: {len(connected_clients)})")

async def broadcast_message(message):
    """Optimized broadcast - sends to all clients in parallel for lower latency"""
    if connected_clients:
        # Pre-serialize message once for all clients
        message_json = json.dumps(message)
        clients_copy = connected_clients.copy()
        
        # Send to all clients concurrently using gather
        async def send_to_client(client):
            try:
                await client.send(message_json)
                return None
            except websockets.exceptions.ConnectionClosed:
                return client
            except Exception as e:
                return client
        
        results = await asyncio.gather(*[send_to_client(c) for c in clients_copy], return_exceptions=True)
        
        # Remove disconnected clients
        for result in results:
            if result is not None and not isinstance(result, Exception):
                connected_clients.discard(result)

detector = None
posture_analyzer = None
camera_client = None
running = True
frame_count = 0
broadcast_count = 0

backend_fps = 0
fps_counter = 0
fps_time = time.time()

perfect_posture_count = 0
PERFECT_POSTURE_THRESHOLD = 8

loop = None

class ModelLoadTimeout(Exception):
    pass

def timeout_handler(signum, frame):
    raise ModelLoadTimeout("Model loading timed out")

def load_model_with_timeout(model_path, use_ncnn=True, timeout_seconds=30):
    if use_ncnn:
        print(f"Attempting to load NCNN model with {timeout_seconds}s timeout...")
        
        old_handler = signal.signal(signal.SIGALRM, timeout_handler)
        signal.alarm(timeout_seconds)
        
        try:
            detector = PoseDetector(
                model_path=model_path,
                use_ncnn=True,
                img_size=320,
                threads=4
            )
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old_handler)
            print("✓ NCNN model loaded successfully")
            return detector, "NCNN"
            
        except (ModelLoadTimeout, Exception) as e:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old_handler)
            
            print(f"⚠ NCNN model loading failed: {e}")
            print("Falling back to PyTorch model...")
            
            try:
                detector = PoseDetector(
                    model_path=model_path,
                    use_ncnn=False,
                    img_size=320,
                    threads=4
                )
                print("✓ PyTorch model loaded successfully (fallback)")
                return detector, "PyTorch (fallback)"
            except Exception as pytorch_error:
                raise RuntimeError(f"Both NCNN and PyTorch model loading failed: {pytorch_error}")
    else:
        detector = PoseDetector(
            model_path=model_path,
            use_ncnn=False,
            img_size=320,
            threads=4
        )
        return detector, "PyTorch"

class SharedMemoryCameraClient:
    def __init__(self, pose_net_size=320):
        self.shm = None
        self.meta_shm = None
        self.frame_array = None
        self.meta_array = None
        self.last_frame_count = -1
        self.frame_width = pose_net_size
        self.frame_height = pose_net_size
        
    def connect(self, max_retries=30, retry_delay=2.0):
        print(f"Connecting to camera server (max {max_retries} retries)...")
        
        for attempt in range(max_retries):
            try:
                self.shm = shared_memory.SharedMemory(name="camera_client_feed", create=False)
                self.meta_shm = shared_memory.SharedMemory(name="camera_meta", create=False)
                
                self._unregister_from_tracker(self.shm)
                self._unregister_from_tracker(self.meta_shm)
                
                self.meta_array = np.ndarray((6,), dtype=np.float64, buffer=self.meta_shm.buf)
                
                for _ in range(50):
                    if self.meta_array[1] > 0:
                        break
                    time.sleep(0.1)
                
                client_size = int(self.meta_array[4])
                if client_size <= 0 or client_size > 2000:
                    raise ValueError(f"Invalid frame size: {client_size}")
                    
                self.frame_width = self.frame_height = client_size
                self.frame_array = np.ndarray((client_size, client_size, 3), dtype=np.uint8, buffer=self.shm.buf)
                
                print(f"✓ Connected to camera server ({client_size}x{client_size})")
                return True
                
            except FileNotFoundError:
                if attempt == 0:
                    print("⚠ Camera server not found, waiting...")
            except Exception as e:
                if attempt == 0:
                    print(f"⚠ Connection error: {e}")
            
            if attempt < max_retries - 1:
                time.sleep(retry_delay)
        
        print("✗ Failed to connect to camera server")
        return False
    
        
    def _unregister_from_tracker(self, shm_obj):
        if shm_obj is None:
            return
            
        try:
            import multiprocessing.resource_tracker as rt
            rt.unregister(shm_obj._name, "shared_memory")
        except (KeyError, AttributeError, ImportError, OSError):
            pass
        except Exception:
            pass
    
    def _list_shared_memory_blocks(self):
        try:
            if os.path.exists('/dev/shm'):
                shm_files = os.listdir('/dev/shm')
                camera_blocks = [f for f in shm_files if 'camera' in f.lower()]
                if camera_blocks:
                    print(f"  Found camera-related shared memory blocks: {camera_blocks}")
                else:
                    print(f"  No camera-related shared memory blocks found in /dev/shm")
                    print(f"  Available blocks: {shm_files[:10]}{'...' if len(shm_files) > 10 else ''}")
            else:
                print("  /dev/shm not available for listing")
        except Exception as e:
            print(f"  Could not list shared memory blocks: {e}")
    
    def read(self):
        if self.meta_array is None or self.frame_array is None:
            return False, None
        
        current_frame_count = int(self.meta_array[1])
        
        if current_frame_count != self.last_frame_count:
            frame = self.frame_array.copy()
            self.last_frame_count = current_frame_count
            return True, frame
        else:
            return False, None
    
    def get_frame_size(self):
        return self.frame_width, self.frame_height
    
    def cleanup(self):
        print("Cleaning up camera client shared memory...")
        
        if hasattr(self, 'meta_array') and self.meta_array is not None:
            try:
                self.meta_array[5] = 1.0
                self.meta_array[6] = 0.0
                print("✓ Set disconnect signal for camera server")
            except Exception as e:
                print(f"⚠ Warning: Could not set disconnect signal: {e}")
        
        time.sleep(0.2)
        
        for shm, name in [(self.shm, "frame"), (self.meta_shm, "metadata")]:
            if shm:
                try:
                    shm.close()
                    print(f"✓ Closed {name} shared memory")
                except Exception as e:
                    print(f"⚠ Warning: Could not close {name} shared memory: {e}")
        
        self.shm = None
        self.meta_shm = None
        self.frame_array = None
        self.meta_array = None

def is_posture_perfect(posture_analysis):
    if not posture_analysis:
        return False
    
    required_parts = [
        'left_arm', 'right_arm', 'shoulders', 'neck', 
        'hips', 'left_leg', 'right_leg'
    ]
    
    for part in required_parts:
        if part not in posture_analysis:
            return False
        if posture_analysis[part] != 'perfect':
            return False
    
    return True

def process_and_broadcast():
    global detector, posture_analyzer, camera_client, running
    global frame_count, broadcast_count, backend_fps, fps_counter, fps_time
    global perfect_posture_count

    print("Starting pose detection and broadcast loop...")
    print(f"Broadcasting every {BROADCAST_EVERY_N_FRAMES} frames")
    print()
    
    # Debug counters
    frames_read = 0
    frames_processed = 0
    last_debug_time = time.time()

    while running:
        try:
            start_time = time.time()

            # Read frame from shared memory
            ret, frame = camera_client.read()
            
            if not ret:
                # No new frame - minimal sleep for fast polling
                time.sleep(0.0001)  # 0.1ms for lower latency polling
                continue
            
            frames_read += 1

            # Run pose detection
            results = detector.detect(frame)
            frames_processed += 1
            
            # Debug output less frequently to reduce I/O overhead
            if frames_processed % 300 == 1:
                current_time = time.time()
                elapsed = current_time - last_debug_time
                if elapsed > 0:
                    print(f"📊 FPS: {frames_processed/elapsed:.1f}, clients: {len(connected_clients)}")
                    frames_read = 0
                    frames_processed = 0
                    last_debug_time = current_time

            # Analyze posture
            posture_data = {}
            keypoints_data = []

            if results is not None and results.keypoints is not None:
                keypoints = results.keypoints.data.cpu().numpy()

                if len(keypoints) > 0:
                    person_kpts = keypoints[0]  # First person

                    # Posture analysis
                    posture_data = posture_analyzer.analyze_posture(person_kpts)
                    
                    # Check if posture is perfect
                    if is_posture_perfect(posture_data):
                        perfect_posture_count += 1
                        print(f"Perfect posture detected! ({perfect_posture_count}/{PERFECT_POSTURE_THRESHOLD})")
                        
                        # Exit if we've maintained perfect posture for enough frames
                        if perfect_posture_count >= PERFECT_POSTURE_THRESHOLD:
                            print("\n" + "=" * 60)
                            print("🎉 PERFECT POSTURE ACHIEVED! 🎉")
                            print("All body parts are in perfect alignment.")
                            print("Triggering high-resolution capture...")
                            print("=" * 60)
                            
                            # Set capture trigger for camera server (perfect posture)
                            if camera_client and hasattr(camera_client, 'meta_array'):
                                try:
                                    camera_client.meta_array[5] = 2.0  # Set perfect posture trigger
                                    camera_client.meta_array[6] = 1.0  # Set success flag
                                    print("✓ Perfect posture capture trigger set for camera server")
                                except:
                                    pass
                            
                            # Send final message to clients
                            if len(connected_clients) > 0:
                                final_message = {
                                    'status': 'perfect_posture_achieved',
                                    'message': 'Perfecte houding behouden - programma voltooid',
                                    'timestamp': time.time()
                                }
                                # Schedule the broadcast in the event loop
                                try:
                                    if loop and loop.is_running():
                                        future = asyncio.run_coroutine_threadsafe(
                                            broadcast_message(final_message), loop
                                        )
                                        future.result(timeout=2.0)  # Wait for broadcast to complete
                                        print("✓ Final message sent to all clients")
                                except Exception as e:
                                    print(f"Warning: Failed to send final broadcast: {e}")
                            
                            # Give clients time to receive the message, then stop the server
                            print("Stopping server in 3 seconds...")
                            time.sleep(3)
                            print("✓ Perfect posture sequence complete - stopping server")
                            running = False
                            break
                    else:
                        # Reset counter if posture is not perfect
                        if perfect_posture_count > 0:
                            print(f"Posture no longer perfect. Resetting counter.")
                        perfect_posture_count = 0

                    # Convert keypoints to compact array format for minimal latency
                    # Format: [[x, y, conf], ...] - 17 keypoints, indexed by KEYPOINT order
                    # This reduces JSON payload size by ~70% compared to named objects
                    if frame_count % BROADCAST_EVERY_N_FRAMES == 0:
                        frame_width, frame_height = camera_client.get_frame_size()
                        inv_width = 1.0 / frame_width
                        inv_height = 1.0 / frame_height
                        # Use list comprehension for speed, round to 4 decimals
                        keypoints_data = [
                            [round(kpt[0] * inv_width, 4), 
                             round(kpt[1] * inv_height, 4), 
                             round(float(kpt[2]), 2)]
                            for kpt in person_kpts
                        ]
                else:
                    # No person detected - reset perfect posture counter
                    if perfect_posture_count > 0:
                        print(f"No person detected. Resetting perfect posture counter.")
                        perfect_posture_count = 0
            else:
                # No results or no keypoints - reset perfect posture counter
                if perfect_posture_count > 0:
                    print(f"No pose detection results. Resetting perfect posture counter.")
                    perfect_posture_count = 0

            # Broadcast to clients (every N frames to save CPU)
            if frame_count % BROADCAST_EVERY_N_FRAMES == 0 and len(connected_clients) > 0:
                if len(keypoints_data) > 0:
                    # Minimal payload for lowest latency
                    # k=keypoints (compact array), p=posture, t=timestamp
                    message = {
                        'k': keypoints_data,
                        'p': posture_analyzer.get_export_data(),
                        't': time.time()
                    }
                    # Debug: Log broadcast
                    if broadcast_count % 60 == 0:
                        print(f"📡 Broadcasting: {len(keypoints_data)} kpts")
                else:
                    # Minimal heartbeat
                    message = {'k': [], 't': time.time()}
                    # Debug: Log no person
                    if broadcast_count % 30 == 0:
                        print(f"📡 Broadcasting heartbeat (no person detected)")
                
                # Schedule the broadcast in the event loop (non-blocking for low latency)
                try:
                    if loop and loop.is_running():
                        # Fire-and-forget: don't wait for result to minimize latency
                        asyncio.run_coroutine_threadsafe(
                            broadcast_message(message), loop
                        )
                except Exception:
                    pass  # Silently handle broadcast errors for performance
                broadcast_count += 1

            # Update FPS counter (less frequently)
            fps_counter += 1
            current_time = time.time()
            if current_time - fps_time >= 2.0:  # Update every 2 seconds
                backend_fps = fps_counter / (current_time - fps_time)
                fps_counter = 0
                fps_time = current_time

            frame_count += 1

            # No sleep needed - let the camera frame rate be the limiting factor
            # This gives lowest possible latency

        except Exception as e:
            # Minimal delay on error
            time.sleep(0.01)
            continue

    print("✓ Processing loop stopped")

def initialize():
    global detector, posture_analyzer, camera_client

    print("Initializing pose detection server...")
    
    # Load configuration
    config = load_config()
    model_path = config["pose_net"]["model"]
    pose_net_size = config["camera"]["pose_net"]
    
    print(f"Using model: {model_path}")
    print(f"Pose net size: {pose_net_size}")

    try:
        detector, model_format = load_model_with_timeout(
            model_path=model_path,
            use_ncnn=True,
            timeout_seconds=30
        )
        print(f"✓ Pose detector ready ({model_format})")
    except Exception as e:
        print(f"✗ Failed to initialize pose detector: {e}")
        raise

    posture_analyzer = PostureAnalyzer()
    print("✓ Posture analyzer ready")

    camera_client = SharedMemoryCameraClient(pose_net_size=pose_net_size)
    if not camera_client.connect(max_retries=30, retry_delay=2.0):
        raise RuntimeError("Failed to connect to camera server")

    print("✓ All systems ready")

async def start_websocket_server():
    server = await websockets.serve(handle_client, HOST, PORT)
    print(f"\n🚀 WebSocket server running at ws://{HOST}:{PORT}")
    print(f"Broadcasting every {BROADCAST_EVERY_N_FRAMES} frames")
    print("Press Ctrl+C to stop")
    print()
    return server

async def run_server_until_done():
    global running
    
    server = await start_websocket_server()
    
    try:
        while running:
            await asyncio.sleep(0.5)
    finally:
        server.close()
        await server.wait_closed()
        print("✓ WebSocket server stopped")

def main():
    global loop, running
    
    try:
        initialize()

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        processing_thread = threading.Thread(target=process_and_broadcast, daemon=True)
        processing_thread.start()

        time.sleep(0.1)

        loop.run_until_complete(run_server_until_done())
        
    except KeyboardInterrupt:
        print("\n✓ Stopped by user")
    except Exception as e:
        print(f"\n✗ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        running = False
        time.sleep(1.0)
        
        if camera_client is not None:
            camera_client.cleanup()
            
        if loop and not loop.is_closed():
            try:
                pending = asyncio.all_tasks(loop)
                for task in pending:
                    task.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            except Exception:
                pass
            loop.close()
        print("✓ Cleanup complete")

if __name__ == "__main__":
    main()