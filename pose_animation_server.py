"""
Pose-Driven Spine Character Animation Server
Optimized for Raspberry Pi 5

USAGE:
    python pose_animation_server.py

FEATURES:
    - YOLO11n-pose detection (30-40 fps)
    - Real-time posture analysis
    - WebSocket streaming to browser
    - Spine WebGL character animation
    - Auto-opens browser on startup

CONTROLS:
    - Press 'q' in debug window to quit
    - Browser auto-refreshes on disconnect
"""

import cv2
import time
import subprocess
import threading
import os
from queue import Queue
from flask import Flask, render_template
from flask_socketio import SocketIO
import json

# Import our pose detection module
from pose_detection import PoseDetector, PostureAnalyzer, KEYPOINT_NAMES

def load_config():
    """Load configuration from ROBOT_CONFIG environment variable"""
    config_path = os.environ.get('ROBOT_CONFIG')
    if not config_path:
        raise ValueError("ROBOT_CONFIG environment variable not set")
    
    with open(config_path, 'r') as f:
        return json.load(f)

# =============================================================================
# CONFIGURATION
# =============================================================================

# Debug window (set to False to disable OpenCV window)
ENABLE_DEBUG_WINDOW = False  # Disabled for lower latency

# Camera presets (9:16 aspect ratio for portrait mode)
CAMERA_PRESETS = {
    'auto': None,  # Auto-detect best resolution
    'low': (480, 854),      # 480x854 (low quality, fastest)
    'medium': (720, 1280),  # 720x1280 (medium quality)
    'high': (1080, 1920),   # 1080x1920 (high quality, slowest)
}

# Selected preset
CAMERA_PRESET = 'auto'  # ← CHANGE THIS TO 'low', 'medium', or 'high'

# WebSocket broadcast settings (optimize for Pi 5)
BROADCAST_EVERY_N_FRAMES = 2  # Send every 2nd frame (15 Hz @ 30fps detection)

# Server settings
HOST = '0.0.0.0'
PORT = 5000
AUTO_OPEN_BROWSER = True  # Auto-open browser on startup

# =============================================================================
# FLASK & SOCKETIO SETUP
# =============================================================================

app = Flask(__name__, static_folder='static', template_folder='static')
app.config['SECRET_KEY'] = 'pose-animation-secret'
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# =============================================================================
# GLOBAL STATE
# =============================================================================

detector = None
posture_analyzer = None
camera = None
running = True
frame_count = 0
broadcast_count = 0

# Statistics
backend_fps = 0
fps_counter = 0
fps_time = time.time()

# =============================================================================
# CAMERA SETUP
# =============================================================================

def setup_camera(camera_id=0, preset='auto', resolution=None):
    """
    Initialize camera with preset or auto-detect

    Args:
        camera_id: Camera device ID
        preset: 'auto', 'low', 'medium', or 'high'
        resolution: Optional resolution override as [width, height]

    Returns:
        OpenCV VideoCapture object
    """
    print(f"Initializing camera (preset: {preset})...")

    cap = cv2.VideoCapture(camera_id)

    if not cap.isOpened():
        # Try alternative camera indices
        for alt_id in range(1, 4):
            print(f"Camera {camera_id} not found, trying camera {alt_id}...")
            cap = cv2.VideoCapture(alt_id)
            if cap.isOpened():
                camera_id = alt_id
                break

    if not cap.isOpened():
        raise RuntimeError(f"Failed to open camera {camera_id}")

    # Apply preset resolution if specified
    if resolution:
        # Use config resolution if provided
        width, height = resolution
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        print(f"  - Requested resolution from config: {width}x{height}")
    else:
        resolution = CAMERA_PRESETS.get(preset)
        if resolution:
            width, height = resolution
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            print(f"  - Requested resolution: {width}x{height}")

    # Optimize camera settings
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # Minimize latency
    cap.set(cv2.CAP_PROP_FPS, 30)

    # Verify actual settings
    actual_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    actual_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    print(f"✓ Camera {camera_id} initialized")
    print(f"  - Actual resolution: {actual_width}x{actual_height}")
    print()

    return cap

# =============================================================================
# WEBSOCKET ROUTES
# =============================================================================

@app.route('/')
def index():
    """Serve main page"""
    return render_template('index.html')

@socketio.on('connect')
def handle_connect():
    """Handle client connection"""
    print(f"✓ Client connected")

@socketio.on('disconnect')
def handle_disconnect():
    """Handle client disconnection"""
    print(f"✗ Client disconnected")

# =============================================================================
# POSE PROCESSING & BROADCAST
# =============================================================================

def process_and_broadcast():
    """
    Main processing loop - runs in separate thread
    Captures frames, detects poses, analyzes posture, and broadcasts via WebSocket
    """
    global detector, posture_analyzer, camera, running
    global frame_count, broadcast_count, backend_fps, fps_counter, fps_time

    print("Starting pose detection and broadcast loop...")
    print(f"Broadcasting every {BROADCAST_EVERY_N_FRAMES} frames")
    print()

    while running:
        start_time = time.time()

        # Capture frame
        ret, frame = camera.read()
        if not ret:
            print("Failed to grab frame")
            break

        # Run pose detection
        results = detector.detect(frame)

        # Analyze posture
        posture_data = {}
        keypoints_data = []

        if results is not None and results.keypoints is not None:
            keypoints = results.keypoints.data.cpu().numpy()

            if len(keypoints) > 0:
                person_kpts = keypoints[0]  # First person

                # Posture analysis
                posture_data = posture_analyzer.analyze_posture(person_kpts)

                # Convert keypoints to serializable format
                # Only send if broadcasting this frame
                if frame_count % BROADCAST_EVERY_N_FRAMES == 0:
                    for i, kpt in enumerate(person_kpts):
                        x, y, conf = float(kpt[0]), float(kpt[1]), float(kpt[2])
                        # Normalize coordinates to 0-1 range
                        h, w = frame.shape[:2]
                        keypoints_data.append({
                            'name': KEYPOINT_NAMES[i],
                            'x': x / w,
                            'y': y / h,
                            'confidence': conf
                        })

        # Broadcast to clients (every N frames to save CPU)
        if frame_count % BROADCAST_EVERY_N_FRAMES == 0 and len(keypoints_data) > 0:
            # Prepare WebSocket message
            message = {
                'keypoints': keypoints_data,
                'posture': posture_analyzer.get_export_data(),
                'fps': backend_fps,
                'timestamp': time.time()
            }

            # Emit to all connected clients
            socketio.emit('pose_data', message)
            broadcast_count += 1

        # Debug window (optional)
        if ENABLE_DEBUG_WINDOW:
            # Draw skeleton on frame
            debug_frame = detector.draw_results(frame.copy(), results)

            # Add FPS counter
            cv2.putText(debug_frame, f"FPS: {backend_fps:.1f}", (10, 30),
                       cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)

            # Add broadcast info
            cv2.putText(debug_frame, f"Broadcast: {broadcast_count}", (10, 70),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)

            # Show debug window
            cv2.imshow('Pose Detection (Debug)', debug_frame)

            # Check for quit
            if cv2.waitKey(1) & 0xFF == ord('q'):
                print("\nShutting down...")
                running = False
                break

        # Update FPS counter
        fps_counter += 1
        if time.time() - fps_time >= 1.0:
            backend_fps = fps_counter
            fps_counter = 0
            fps_time = time.time()

        frame_count += 1

        # Small delay to prevent CPU saturation
        elapsed = time.time() - start_time
        if elapsed < 0.001:  # Minimum 1ms between frames
            time.sleep(0.001)

    # Cleanup
    if ENABLE_DEBUG_WINDOW:
        cv2.destroyAllWindows()
    print("✓ Processing loop stopped")

# =============================================================================
# INITIALIZATION
# =============================================================================

def initialize():
    """Initialize detector, posture analyzer, and camera"""
    global detector, posture_analyzer, camera

    print("=" * 60)
    print("POSE-DRIVEN SPINE CHARACTER ANIMATION")
    print("Optimized for Raspberry Pi 5")
    print("=" * 60)
    print()
    
    # Load configuration
    config = load_config()
    camera_id = config["camera"]["camera_id"]
    model_path = config["pose_net"]["model"]
    pose_net_size = config["camera"]["pose_net"]
    resolution = config["camera"]["resolution"]
    
    print(f"Camera ID: {camera_id}")
    print(f"Model: {model_path}")
    print(f"Pose net size: {pose_net_size}")
    print(f"Resolution: {resolution}")
    print()

    # Initialize pose detector
    detector = PoseDetector(
        model_path=model_path,
        use_ncnn=True,
        img_size=pose_net_size,
        threads=4
    )

    # Initialize posture analyzer
    posture_analyzer = PostureAnalyzer()

    # Setup camera
    camera = setup_camera(camera_id=camera_id, preset=CAMERA_PRESET, resolution=resolution)

    print("✓ All systems initialized")
    print()

def open_browser():
    """Open browser after short delay"""
    time.sleep(1.5)  # Wait for server to start
    url = f"http://localhost:{PORT}"
    print(f"Opening Firefox in kiosk mode: {url}")
    subprocess.Popen(['firefox', '--kiosk', url])

# =============================================================================
# MAIN ENTRY POINT
# =============================================================================

def main():
    """Main entry point"""
    try:
        # Initialize components
        initialize()

        # Start processing thread
        processing_thread = threading.Thread(target=process_and_broadcast, daemon=True)
        processing_thread.start()
        print("✓ Processing thread started")

        # Auto-open browser
        if AUTO_OPEN_BROWSER:
            browser_thread = threading.Thread(target=open_browser, daemon=True)
            browser_thread.start()

        # Start Flask server
        print(f"\n🚀 Server starting at http://{HOST}:{PORT}")
        print("Press Ctrl+C to stop")
        if ENABLE_DEBUG_WINDOW:
            print("Press 'q' in debug window to quit")
        print()

        socketio.run(app, host=HOST, port=PORT, debug=False, allow_unsafe_werkzeug=True)

    except KeyboardInterrupt:
        print("\n\n✓ Interrupted by user")

    except Exception as e:
        print(f"\n✗ Error: {e}")
        import traceback
        traceback.print_exc()

    finally:
        # Cleanup
        global running
        running = False
        if camera is not None:
            camera.release()
        print("✓ Cleanup complete")

if __name__ == "__main__":
    main()
