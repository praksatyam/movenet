# adventure_server.py
import os
from turtle import delay
# Fix Qt platform plugin error for OpenCV
os.environ['QT_QPA_PLATFORM'] = 'xcb'

import cv2
import time
import webbrowser
import threading
import subprocess
import sys
import signal
import json
import numpy as np
from multiprocessing import shared_memory
from flask import Flask, render_template, request, jsonify, Response
from flask_socketio import SocketIO, emit

# Import pose detection module
try:
    from pose_detection import PoseDetector, PostureAnalyzer, KEYPOINT_NAMES
    POSE_DETECTION_AVAILABLE = True
    print("✅ Pose detection module loaded")
except ImportError as e:
    POSE_DETECTION_AVAILABLE = False
    print(f"⚠️  Pose detection not available: {e}")

# Import ToF reader for calibration
try:
    from tof_reader.reader import ToFReader
    TOF_AVAILABLE = True
    print("✅ ToF reader module loaded")
except ImportError as e:
    TOF_AVAILABLE = False
    print(f"⚠️  ToF reader not available: {e}")

# =============================================================================
# CONFIGURATION
# =============================================================================
HOST = '0.0.0.0'
PORT = 5000
AUTO_OPEN_BROWSER = True

# Pose detection settings
ENABLE_DEBUG_WINDOW = False  # Disabled for lower latency
BROADCAST_EVERY_N_FRAMES = 2

# Camera presets (9:16 aspect ratio)
CAMERA_PRESETS = {
    'auto': None,
    'low': (480, 854),
    'medium': (720, 1280),
    'high': (1080, 1920),
}
CAMERA_PRESET = 'auto'

# Shared memory names (must match camera_server.py)
SHM_FRAME_NAME = "camera_client_feed"
SHM_META_NAME = "camera_meta"

# Track the spawned camera_server.py PID so we can reliably stop it
CAMERA_SERVER_PIDFILE = "/tmp/movenet_camera_server.pid"


_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ACTUATOR_STATE_FILE = os.path.join(_SCRIPT_DIR, "actuator_state.json")

# =============================================================================
# FLASK & SOCKETIO SETUP
# =============================================================================

app = Flask(__name__, static_folder='static', template_folder='static')
app.config['SECRET_KEY'] = 'movement-adventure-secret'
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# =============================================================================
# SESSION STATE
# =============================================================================

class SessionState:
    """Stores session data and manages processes"""
    def __init__(self):
        self.reset()
        self.camera_process = None
        
    def reset(self):
        """Clear all session data"""
        self.user_name = None
        self.user_age = None
        self.current_game = None
        self.measurements = {
            'penguin': None,  # Height measurement
            'parrot': None    # Armspan measurement
        }
        self.height_cm = None
        self.armspan_cm = None
        print(f"Session state reset")

    def set_user_info(self, name, age):
        self.user_name = name
        self.user_age = age
        print(f"User info set: {name}, age {age}")

    def set_measurements(self, height_cm, armspan_cm, game):
        """Store measurement for specific game"""
        if game == 'penguin':
            self.height_cm = height_cm
            self.measurements['penguin'] = {
                'height_cm': height_cm,
                'timestamp': time.time()
            }
            print(f"✅ Height stored for penguin: {height_cm:.1f}cm")
        
        elif game == 'parrot':
            self.armspan_cm = armspan_cm
            self.measurements['parrot'] = {
                'armspan_cm': armspan_cm,
                'timestamp': time.time()
            }
            print(f"✅ Armspan stored for parrot: {armspan_cm:.1f}cm")

    def get_all_data(self):
        """Get all session data for receipt generation"""
        return {
            'name': self.user_name,
            'age': self.user_age,
            'measurements': self.measurements.copy(),
            'height_cm': self.height_cm,
            'armspan_cm': self.armspan_cm
        }

session = SessionState()

# =============================================================================
# CONFIGURATION LOADER
# =============================================================================

def load_robot_config():
    """Load robot configuration"""
    config_path = os.environ.get('ROBOT_CONFIG')
    if not config_path:
        raise ValueError("ROBOT_CONFIG environment variable not set")
    
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"Config file not found: {config_path}")
    
    with open(config_path, 'r') as f:
        return json.load(f)

# Load config once at startup
try:
    CONFIG = load_robot_config()
    print(f"✅ Configuration loaded from {os.environ.get('ROBOT_CONFIG')}")
except Exception as e:
    print(f"❌ Failed to load configuration: {e}")
    sys.exit(1)

# =============================================================================
# GLOBAL STATE
# =============================================================================

# Pose detection
detector = None
posture_analyzer = None
pose_camera_client = None  # Separate camera client for pose detection
frame_count = 0
broadcast_count = 0
backend_fps = 0
fps_counter = 0
fps_time = time.time()
pose_detection_running = False

# System state
tof_reader = None
running = True

# Calibration state
calibration_active = False
calibration_data = {'sensor1': None, 'sensor2': None, 'angle': None, 'is_calibrated': False}

# Height adjustment state
height_adjustment_active = False
height_adjustment_data = {'height': None, 'threshold': None, 'is_adjusted': False}

# Actuator control state
actuator_disabled = False

# ToF simulation settings
TOF_DEFAULT_SENSOR1 = 0.5
TOF_DEFAULT_SENSOR2 = 0.5
tof_simulation_enabled = False
tof_simulation_sensor1 = TOF_DEFAULT_SENSOR1
tof_simulation_sensor2 = TOF_DEFAULT_SENSOR2
SENSOR_SEPARATION = 0.64  # 64 cm in meters

import math

def calculate_angle(d1, d2):
    """Calculate angle from two distances"""
    if d1 is None or d2 is None:
        return None
    diff = d2 - d1
    angle_rad = math.atan(diff / SENSOR_SEPARATION)
    angle_deg = math.degrees(angle_rad)

    if angle_deg < 1 and angle_deg > -1:
        angle_deg = 0.0
    

    return angle_deg

# =============================================================================
# CAMERA CLIENT (for video streaming)
# =============================================================================

class CameraClient:
    """Simple client to read frames from camera_server.py shared memory"""
    
    def __init__(self):
        self.shm = None
        self.meta_shm = None
        self.frame_array = None
        self.meta_array = None
        self.connected = False
        self.last_frame_count = -1
        
    def connect(self, timeout=10):
        """Connect to camera server shared memory"""
        try:
            print("Connecting to camera server...")
            
            start_time = time.time()
            while time.time() - start_time < timeout:
                try:
                    self.shm = shared_memory.SharedMemory(name=SHM_FRAME_NAME)
                    self.meta_shm = shared_memory.SharedMemory(name=SHM_META_NAME)
                    break
                except FileNotFoundError:
                    time.sleep(0.2)
            else:
                print("Error: Camera server not running. Please start camera_server.py first.")
                return False
            
            # Map metadata (float64[7])
            self.meta_array = np.ndarray((7,), dtype=np.float64, buffer=self.meta_shm.buf)
            
            # Wait for the first frame
            while int(self.meta_array[1]) == 0:
                time.sleep(0.01)
            
            client_size = int(self.meta_array[4])
            server_w = int(self.meta_array[2])
            server_h = int(self.meta_array[3])
            print(f"Client frame dimensions: {client_size}x{client_size}")
            print(f"Server frame dimensions: {server_w}x{server_h}")
            
            # Map the frame buffer with client dimensions
            self.frame_array = np.ndarray((client_size, client_size, 3), dtype=np.uint8, buffer=self.shm.buf)
            
            self.connected = True
            self.last_frame_count = -1
            print("Successfully connected to shared memory")
            return True
            
        except Exception as e:
            print(f"Error connecting to shared memory: {e}")
            return False
    
    def get_frame(self):
        """Get latest frame, only when a new frame is available"""
        if not self.connected or self.frame_array is None or self.meta_array is None:
            return None
        try:
            current_frame_count = int(self.meta_array[1])
            if current_frame_count != self.last_frame_count:
                frame = self.frame_array.copy()
                self.last_frame_count = current_frame_count
                return frame
            return None
        except Exception:
            return None
    
    def disconnect(self):
        """Disconnect from shared memory"""
        # No control signals needed on disconnect; just close mappings

        if self.shm:
            try:
                self.shm.close()
                print("✓ Frame shared memory closed")
            except Exception as e:
                print(f"⚠️  Error closing frame shm: {e}")
        
        if self.meta_shm:
            try:
                self.meta_shm.close()
                print("✓ Metadata shared memory closed")
            except Exception as e:
                print(f"⚠️  Error closing meta shm: {e}")
        
        self.connected = False
        self.shm = None
        self.meta_shm = None
        self.frame_array = None
        self.meta_array = None

camera_client = CameraClient()

# =============================================================================
# CAMERA SETUP (for pose detection)
# =============================================================================

def setup_camera(camera_id=0, preset='auto'):
    """Initialize camera with preset or auto-detect"""
    print(f"Initializing camera (preset: {preset})...")

    cap = cv2.VideoCapture(camera_id)

    if not cap.isOpened():
        for alt_id in range(1, 4):
            print(f"Camera {camera_id} not found, trying camera {alt_id}...")
            cap = cv2.VideoCapture(alt_id)
            if cap.isOpened():
                camera_id = alt_id
                break

    if not cap.isOpened():
        raise RuntimeError(f"Failed to open camera {camera_id}")

    resolution = CAMERA_PRESETS.get(preset)
    if resolution:
        width, height = resolution
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)

    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    cap.set(cv2.CAP_PROP_FPS, 30)

    actual_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    actual_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    print(f"Camera {camera_id} initialized: {actual_width}x{actual_height}")
    return cap

def _stop_stale_camera_server_from_pidfile():
    """Stop a previously-spawned camera_server.py if it was left running."""
    try:
        if not os.path.exists(CAMERA_SERVER_PIDFILE):
            return

        with open(CAMERA_SERVER_PIDFILE, "r") as f:
            pid_str = f.read().strip()
        if not pid_str:
            return

        pid = int(pid_str)
        os.kill(pid, 0)  # Check if process exists

        print(f"⚠️  Found stale camera_server (PID {pid}); stopping it...")
        try:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        except Exception:
            os.kill(pid, signal.SIGTERM)

        deadline = time.time() + 3
        while time.time() < deadline:
            try:
                os.kill(pid, 0)
                time.sleep(0.1)
            except OSError:
                break
        else:
            try:
                os.killpg(os.getpgid(pid), signal.SIGKILL)
            except Exception:
                try:
                    os.kill(pid, signal.SIGKILL)
                except Exception:
                    pass

    except (FileNotFoundError, OSError):
        pass
    except Exception:
        pass
    finally:
        try:
            os.remove(CAMERA_SERVER_PIDFILE)
        except Exception:
            pass

display_running = False

def load_actuator_state():
    """Load actuator disabled state from file"""
    global actuator_disabled
    try:
        print(f"📂 Loading actuator state from: {ACTUATOR_STATE_FILE}")
        if os.path.exists(ACTUATOR_STATE_FILE):
            with open(ACTUATOR_STATE_FILE, 'r') as f:
                data = json.load(f)
                actuator_disabled = data.get('disabled', False)
            status = "disabled" if actuator_disabled else "enabled"
            print(f"✅ Loaded actuator state: {status}")
        else:
            print("ℹ️  No saved actuator state found, defaulting to enabled")
            actuator_disabled = False
    except Exception as e:
        print(f"⚠️  Error loading actuator state: {e}, defaulting to enabled")
        import traceback
        traceback.print_exc()
        actuator_disabled = False

# =============================================================================
# CAMERA DISPLAY THREAD
# =============================================================================

def camera_display_thread():
    """Display camera feed in OpenCV window and handle keyboard input"""
    global display_running
    
    print("Starting camera display thread...")
    
    wait_count = 0
    while display_running and not camera_client.connected:
        time.sleep(0.1)
        wait_count += 1
        if wait_count > 50:
            print("⚠️  Display thread timeout")
            return
    
    if not display_running:
        print("Display thread stopped before camera connected")
        return
    
    print("✅ Display thread connected to camera, creating window...")
    
    cv2.namedWindow('Movement Adventure - Camera View', cv2.WINDOW_NORMAL)
    cv2.resizeWindow('Movement Adventure - Camera View', 640, 640)
    
    print("✅ OpenCV window created")
    
    frames_displayed = 0
    
    while display_running:
        if not camera_client.connected:
            print("⚠️  Camera disconnected during display")
            time.sleep(0.1)
            continue
        
        frame = camera_client.get_frame()
        
        # Only update display when we have a NEW frame
        if frame is not None:
            display_frame = frame.copy()
            
            cv2.putText(display_frame, f"Game: {session.current_game or 'None'}", (10, 30),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
            
            if session.height_cm:
                cv2.putText(display_frame, f"Height: {session.height_cm:.1f}cm", (10, 60),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
            if session.armspan_cm:
                cv2.putText(display_frame, f"Armspan: {session.armspan_cm:.1f}cm", (10, 90),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
            
            cv2.imshow('Movement Adventure - Camera View', display_frame)
            
            frames_displayed += 1
            if frames_displayed == 1:
                print(f"✅ First frame displayed for {session.current_game} game")
        
        # Always check keyboard input to keep window responsive
        key = cv2.waitKey(1) & 0xFF
        
        if key == ord('q'):
            print("\nQuitting from camera display...")
            cleanup()
            os._exit(0)
        
        elif key == ord('s'):
            print("\n[KEYBOARD] 's' pressed - triggering measurement")
            trigger_measurement_from_key()
        
        time.sleep(0.01)
    
    print("Display thread stopping, destroying window...")
    cv2.destroyAllWindows()
    time.sleep(0.1)
    print("✓ Camera display window destroyed")


def trigger_measurement_from_key():
    """Trigger measurement when 's' key is pressed"""
    global display_running
    
    if not session.camera_process:
        print("⚠️  Camera not running, cannot measure")
        return
    
    if not session.current_game:
        print("⚠️  No active game, cannot measure")
        return
    
    print(f"\n🎯 Triggering measurement for {session.current_game} game")
    
    def do_measurement():
        global display_running
        
        current_game = session.current_game
        
        print("⏸️  Stopping display for measurement...")
        display_running = False
        time.sleep(0.5)
        
        camera_client.disconnect()
        
        socketio.emit('measurement_started', {'game': current_game})
        
        print("⏳ Waiting for camera server to capture...")
        try:
            session.camera_process.wait(timeout=30)
            print("✅ Camera server finished")
        except subprocess.TimeoutExpired:
            print("⚠️  Camera timeout, forcing stop...")
            stop_camera_server(session.camera_process)
        
        session.camera_process = None
        
        print("📊 Running measurement system...")
        success, measurement_data = run_measurement_system('armspan' if session.current_game == 'parrot' else 'height')
        
        if success:
            session.set_measurements(
                measurement_data['height_cm'],
                measurement_data['armspan_cm'],
                current_game
            )
            
            socketio.emit('measurement_complete', {
                'game': current_game,
                'height_cm': measurement_data['height_cm'],
                'armspan_cm': measurement_data['armspan_cm']
            })
            
            print(f"✅ Measurement complete!")
            print(f"   Height: {measurement_data['height_cm']:.1f} cm")
            print(f"   Armspan: {measurement_data['armspan_cm']:.1f} cm")
            
            time.sleep(1)
            
            if current_game == 'penguin':
                print("\n🔄 Auto-advancing to parrot game...")
                next_game = 'parrot'
                
                # Stop camera - it will be restarted after video3 ends
                print("   → Stopping camera (will restart after video3 ends)...")
                if session.camera_process:
                    stop_camera_server(session.camera_process)
                    session.camera_process = None
                
                print(f"   → Emitting advance_page event")
                socketio.emit('advance_page', {
                    'from': current_game,
                    'to': next_game,
                    'camera_ready': False
                })
                    
            elif current_game == 'parrot':
                print("\n✅ All measurements complete! Playing final video...")
                
                # Stop camera - not needed anymore
                print("   → Stopping camera...")
                if session.camera_process:
                    stop_camera_server(session.camera_process)
                    session.camera_process = None
                
                socketio.emit('advance_page', {
                    'from': current_game,
                    'to': 'receipt',
                    'camera_ready': False
                })
                
                # Print receipt in background
                def print_receipt_in_background():
                    print("  → Printing receipt in background...")
                    print_success = print_receipt()
                    if print_success:
                        print("✅ Receipt printed successfully!")
                    else:
                        print("⚠️  Receipt printing failed")
                
                receipt_thread = threading.Thread(target=print_receipt_in_background, daemon=True)
                receipt_thread.start()
        else:
            socketio.emit('measurement_failed', {
                'game': current_game,
                'error': 'Processing failed'
            })
            print("❌ Measurement failed")
            
            print("\n🔄 Restarting camera to retry...")
            restart_camera_session()
    
    measurement_thread = threading.Thread(target=do_measurement, daemon=True)
    measurement_thread.start()


# =============================================================================
# TOF BROADCAST THREAD
# =============================================================================

def tof_broadcast_thread():
    """Broadcast ToF data during calibration"""
    global tof_reader, calibration_active, running
    global tof_simulation_enabled, tof_simulation_sensor1, tof_simulation_sensor2
    
    print("✅ ToF broadcast thread started")
    
    while running:
        if calibration_active:
            d1, d2 = None, None
            
            if tof_reader is not None and not tof_simulation_enabled:
                d1, d2 = tof_reader.get_distances()
            elif tof_simulation_enabled:
                d1 = tof_simulation_sensor1
                d2 = tof_simulation_sensor2
            
            if d1 is not None and d2 is not None:
                d1 = round(d1, 2)
                d2 = round(d2, 2)+0.015
                
                # Calculate angle with rounding
                angle_deg = calculate_angle(d1, d2)
                socketio.emit('tof_data', {
                    'sensor1': d1,
                    'sensor2': d2,
                    'angle': angle_deg,
                    'simulation': tof_simulation_enabled
                })
        
        time.sleep(0.1)
    
    print("ToF broadcast thread stopped")

# =============================================================================
# POSE PROCESSING & BROADCAST
# =============================================================================

def process_and_broadcast():
    """Main processing loop - reads frames from camera server shm, detects poses, broadcasts"""
    global detector, posture_analyzer, pose_camera_client, running, pose_detection_running
    global frame_count, broadcast_count, backend_fps, fps_counter, fps_time

    print("Starting pose detection loop (waiting for camera server)...")

    # Wait for camera server to be available
    while running and pose_detection_running:
        if pose_camera_client and pose_camera_client.connected:
            break
        time.sleep(0.1)
    
    if not running or not pose_detection_running:
        print("Pose detection stopped before camera connected")
        return
    
    print("✅ Pose detection connected to camera server")

    while running and pose_detection_running:
        start_time = time.time()

        # Get frame from shared memory
        frame = pose_camera_client.get_frame() if pose_camera_client else None
        if frame is None:
            time.sleep(0.01)
            continue

        results = detector.detect(frame)

        posture_data = {}
        keypoints_data = []

        if results is not None and results.keypoints is not None:
            keypoints = results.keypoints.data.cpu().numpy()

            if len(keypoints) > 0:
                person_kpts = keypoints[0]
                posture_data = posture_analyzer.analyze_posture(person_kpts)

                if frame_count % BROADCAST_EVERY_N_FRAMES == 0:
                    for i, kpt in enumerate(person_kpts):
                        x, y, conf = float(kpt[0]), float(kpt[1]), float(kpt[2])
                        h, w = frame.shape[:2]
                        keypoints_data.append({
                            'name': KEYPOINT_NAMES[i],
                            'x': x / w,
                            'y': y / h,
                            'confidence': conf
                        })

        # Broadcast to clients
        if frame_count % BROADCAST_EVERY_N_FRAMES == 0 and len(keypoints_data) > 0:
            message = {
                'keypoints': keypoints_data,
                'posture': posture_analyzer.get_export_data(),
                'fps': backend_fps,
                'timestamp': time.time()
            }
            socketio.emit('pose_data', message)
            broadcast_count += 1

        # Update FPS
        fps_counter += 1
        if time.time() - fps_time >= 1.0:
            backend_fps = fps_counter
            fps_counter = 0
            fps_time = time.time()

        frame_count += 1

        elapsed = time.time() - start_time
        if elapsed < 0.001:
            time.sleep(0.001)

    print("Processing loop stopped")

# =============================================================================
# CAMERA SERVER MANAGEMENT
# =============================================================================

def start_camera_server():
    """Start camera_server.py as background process"""
    process = None
    try:
        _stop_stale_camera_server_from_pidfile()

        print("\n" + "=" * 60)
        print("STARTING CAMERA SERVER")
        print("=" * 60)
        
        control_repo = next((path for path in CONFIG["module_paths"] if "control" in path), None)
        
        if not control_repo:
            print("❌ No 'control' path found in module_paths")
            return None
        
        print(f"✅ Control repo: {control_repo}")
        
        camera_script = os.path.join(control_repo, 'camera_server.py')
        if not os.path.exists(camera_script):
            print(f"❌ camera_server.py not found at {camera_script}")
            return None
        
        print(f"✅ Found camera_server.py")
        
        venv_python = os.path.join(control_repo, 'venv', 'bin', 'python')
        if os.path.exists(venv_python):
            cmd = [venv_python, camera_script]
            print(f"✅ Using virtual environment")
        else:
            cmd = ['python3', camera_script]
            print(f"⚠️  No virtual environment found, using system python3")
        
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            cwd=control_repo,
            preexec_fn=os.setsid
        )

        try:
            with open(CAMERA_SERVER_PIDFILE, "w") as f:
                f.write(str(process.pid))
        except Exception:
            pass
        
        print(f"✅ Camera server started (PID: {process.pid})")
        print("=" * 60)
        
        def monitor_output():
            if not process.stdout:
                return
            for line in process.stdout:
                print(f"[CAMERA] {line.strip()}")
        
        monitor_thread = threading.Thread(target=monitor_output, daemon=True)
        monitor_thread.start()
        
        time.sleep(2)
        camera_client.connect(timeout=10)
        
        global display_running, pose_camera_client, pose_detection_running
        # display_running = True
        # display_thread = threading.Thread(target=camera_display_thread, daemon=True)
        # display_thread.start()
        print("✅ Camera display started")
        
        # Start pose detection if available
        if POSE_DETECTION_AVAILABLE and detector is not None:
            print("🎯 Starting pose detection with camera server...")
            pose_camera_client = CameraClient()
            if pose_camera_client.connect(timeout=5):
                pose_detection_running = True
                pose_thread = threading.Thread(target=process_and_broadcast, daemon=True)
                pose_thread.start()
                print("✅ Pose detection thread started")
            else:
                print("⚠️  Failed to connect pose detection to camera server")
                pose_camera_client = None
        
        return process
        
    except Exception as e:
        print(f"❌ Error starting camera server: {e}")
        import traceback
        traceback.print_exc()

        if process is not None:
            try:
                stop_camera_server(process)
            except Exception:
                pass
        return None


def run_move_camera():
    """Run move_camera.py to move actuator to measurement position"""
    global actuator_disabled
    
    # Check if actuator is disabled
    if actuator_disabled:
        print("\n" + "=" * 60)
        print("ACTUATOR MOVEMENT DISABLED")
        print("=" * 60)
        print("⚠️  Actuator movement is disabled by admin setting")
        print("✅ Skipping actuator movement")
        print("=" * 60)
        return True
    
    try:
        print("\n" + "=" * 60)
        print("MOVING ACTUATOR (move_camera.py)")
        print("=" * 60)
        
        control_repo = next((path for path in CONFIG["module_paths"] if "control" in path), None)
        
        if not control_repo:
            print("❌ No 'control' path found in module_paths")
            return False
        
        print(f"✅ Control repo: {control_repo}")
        
        move_camera_script = os.path.join(control_repo, 'move_camera.py')
        if not os.path.exists(move_camera_script):
            print(f"❌ move_camera.py not found at {move_camera_script}")
            return False
        
        print(f"✅ Found move_camera.py")
        
        tof1_value = calibration_data['sensor1'] or TOF_DEFAULT_SENSOR1
        
        # Check for virtual environment
        venv_python = os.path.join(control_repo, 'venv', 'bin', 'python')
        if os.path.exists(venv_python):
            cmd = [venv_python, move_camera_script, "--tof1", str(tof1_value)]
            print(f"✅ Using virtual environment")
        else:
            cmd = ['python3', move_camera_script, "--tof1", str(tof1_value)]
            print(f"⚠️  No virtual environment found, using system python3")
        
        print(f"Running: {' '.join(cmd)}")
        
        # Run move_camera.py and wait for it to complete
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30,
            cwd=control_repo
        )
        
        # Print output for debugging
        if result.stdout:
            print(f"--- STDOUT ---")
            for line in result.stdout.split('\n'):
                if line.strip():
                    print(f"[MOVE_CAMERA] {line}")
        
        if result.stderr:
            print(f"--- STDERR ---")
            for line in result.stderr.split('\n'):
                if line.strip():
                    print(f"[MOVE_CAMERA] {line}")
        
        if result.returncode != 0:
            print(f"❌ move_camera.py exited with code {result.returncode}")
            print("=" * 60)
            return False
        
        print(f"✅ Actuator movement complete")
        print("=" * 60)

        # process = start_camera_server()
        # if process is None:
        #     emit('error', {'message': 'Failed to start camera server'})
        #     return
        
        # session.camera_process = process
        # time.sleep(3)
        
        # emit('session_started', {'pid': process.pid})

        return True
        
    except subprocess.TimeoutExpired:
        print(f"❌ Timeout: move_camera.py took longer than 30 seconds")
        print("=" * 60)
        return False
    
    except Exception as e:
        print(f"❌ Exception running move_camera.py: {e}")
        import traceback
        traceback.print_exc()
        print("=" * 60)
        return False


def stop_camera_server(process):
    """Stop the camera server process"""
    global display_running, pose_detection_running, pose_camera_client
    
    if process is None:
        return
    
    # Stop pose detection first
    if pose_detection_running:
        print("Stopping pose detection...")
        pose_detection_running = False
        time.sleep(0.3)
    
    if pose_camera_client is not None:
        pose_camera_client.disconnect()
        pose_camera_client = None
    
    display_running = False
    time.sleep(0.5)
    
    camera_client.disconnect()
    
    try:
        print("Stopping camera server...")
        os.killpg(os.getpgid(process.pid), signal.SIGTERM)
        process.wait(timeout=5)
        print("Camera server stopped")
        
    except subprocess.TimeoutExpired:
        print("Camera server did not stop gracefully, forcing...")
        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        
    except Exception as e:
        print(f"Error stopping camera server: {e}")

    try:
        if os.path.exists(CAMERA_SERVER_PIDFILE):
            os.remove(CAMERA_SERVER_PIDFILE)
    except Exception:
        pass


def restart_camera_session():
    """Restart camera server"""
    print("\n🔄 Restarting camera session...")
    
    if session.camera_process:
        print("  → Stopping existing camera server...")
        stop_camera_server(session.camera_process)
        session.camera_process = None
        time.sleep(1)
    
    print("  → Starting new camera server...")
    process = start_camera_server()
    if process is None:
        print("❌ Failed to restart camera server")
        socketio.emit('error', {'message': 'Failed to restart camera'})
        return False
    
    session.camera_process = process
    
    print("  → Waiting for camera to initialize...")
    time.sleep(3)
    
    print("✅ Camera session restarted successfully!")
    socketio.emit('camera_restarted', {'success': True})
    return True


def run_measurement_system(measurement_type):
    """Run personMeasurementSystem.py and get both measurements"""
    try:
        print(f"\n📸 Running measurement system...")
        
        measurement_repo = next((path for path in CONFIG["module_paths"] if "measurement" in path), None)
        
        if not measurement_repo:
            print("❌ No 'measurement' path found in module_paths")
            return False, None
        
        print(f"✅ Measurement repo: {measurement_repo}")
        
        measurement_script = os.path.join(measurement_repo, 'personMeasurementSystem.py')
        
        if not os.path.exists(measurement_script):
            print(f"❌ personMeasurementSystem.py not found at {measurement_script}")
            return False, None
        
        print(f"✅ Found personMeasurementSystem.py")
        
        venv_python = os.path.join(measurement_repo, 'venv', 'bin', 'python')
        
        # Build command with ToF argument
        tof1_value = calibration_data['sensor1'] or TOF_DEFAULT_SENSOR1
        
        if os.path.exists(venv_python):
            cmd = [venv_python, measurement_script, '--tof1', str(tof1_value), '--measurement', measurement_type]
            print(f"✅ Using measurement repo's venv")
        else:
            cmd = ['python3', measurement_script, '--tof1', str(tof1_value), '--measurement', measurement_type]
            print(f"⚠️  No venv found, using system python3")
        
        print(f"Running: {' '.join(cmd)}")
        print(f"Script exists: {os.path.exists(measurement_script)}")
        print(f"Python exists: {os.path.exists(cmd[0])}")

        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=120,
            cwd=measurement_repo,
            env=os.environ.copy(),
            shell=False
        )
        
        if result.stdout:
            print(f"--- STDOUT ---")
            print(result.stdout)
            print("--- END STDOUT ---")
        
        if result.stderr:
            print(f"--- STDERR ---")
            print(result.stderr)
            print("--- END STDERR ---")
        
        if result.returncode != 0:
            print(f"❌ personMeasurementSystem.py exited with code {result.returncode}")
            return False, None
        
        stdout_stripped = result.stdout.strip()
        
        if not stdout_stripped:
            print(f"❌ No output from personMeasurementSystem.py")
            return False, None
        
        json_line = None
        for line in reversed(stdout_stripped.split('\n')):
            line = line.strip()
            if line.startswith('{'):
                json_line = line
                break
        
        if not json_line:
            print(f"❌ No JSON output found")
            return False, None
        
        try:
            measurement_data = json.loads(json_line)
            print(f"✅ Measurement successful:")
            print(f"   Height: {measurement_data.get('height_cm', 0):.1f} cm")
            print(f"   Armspan: {measurement_data.get('armspan_cm', 0):.1f} cm")
            return True, measurement_data
            
        except json.JSONDecodeError as e:
            print(f"❌ JSON decode error: {e}")
            return False, None
    
    except subprocess.TimeoutExpired:
        print(f"❌ Timeout: measurement took longer than 120 seconds")
        return False, None
    
    except Exception as e:
        print(f"❌ Exception running measurement: {e}")
        import traceback
        traceback.print_exc()
        return False, None


# =============================================================================
# RECEIPT PRINTING - FIXED VERSION
# =============================================================================

def print_receipt():
    """Print receipt with measurement results"""
    try:
        printer_repo = next((path for path in CONFIG["module_paths"] if "printer" in path), None)
        if not printer_repo:
            print("❌ No 'printer' path found in module_paths")
            return False
        
        print(f"✅ Printer repo: {printer_repo}")
        
        receipt_script = os.path.join(printer_repo, 'print_receipt.py')
        if not os.path.exists(receipt_script):
            print(f"❌ print_receipt.py not found at {receipt_script}")
            return False
        
        # Get user data
        user_data = session.get_all_data()
        
        # Check if we have measurements
        if user_data['height_cm'] is None or user_data['armspan_cm'] is None:
            print("❌ Missing measurements - cannot print receipt")
            return False
        
        # Determine which Python to use
        venv_python = os.path.join(printer_repo, 'venv', 'bin', 'python')
        if os.path.exists(venv_python):
            python_cmd = venv_python
            print(f"✅ Using printer repo's venv")
        else:
            python_cmd = 'python3'
            print(f"⚠️  No venv found, using system python3")
        
        # Find measurement result images
        measurement_repo = next((path for path in CONFIG["module_paths"] if "measurement" in path), None)
        if measurement_repo:
            image_height_path = os.path.join(measurement_repo, 'results', 'image_height.png')
            image_armspan_path = os.path.join(measurement_repo, 'results', 'image_armspan.png')
        else:
            # Fallback to absolute path
            image_height_path = '/home/pi/measurement/results/image_height.png'
            image_armspan_path = '/home/pi/measurement/results/image_armspan.png'
        
        # Check if images exist
        if not os.path.exists(image_height_path):
            print(f"⚠️  Height image not found: {image_height_path}")
            image_height_path = './cover.png'  # Fallback
        
        if not os.path.exists(image_armspan_path):
            print(f"⚠️  Armspan image not found: {image_armspan_path}")
            image_armspan_path = './cover.png'  # Fallback
        
        # Build command with proper argument separation
        # CRITICAL FIX: Each --var takes THREE arguments: --var <key> <value>
        cmd = [
            python_cmd,
            receipt_script,
            '--config', os.environ.get('ROBOT_CONFIG'),
            '--var', 'logo_path', './cover.png',
            '--var', 'title', 'Meetresultaten',
            '--var', 'subtitle', f'{user_data["name"]}, {user_data["age"]} jaar oud',
            '--var', 'date', 'auto',
            '--var', 'measurement_height', f'Lengte: {user_data["height_cm"]:.1f} cm',
            '--var', 'measurement_arm_span', f'Spanwijdte: {user_data["armspan_cm"]:.1f} cm',
            '--var', 'image_height_path', image_height_path,
            '--var', 'image_arm_span_path', image_armspan_path
        ]
        
        print(f"🖨️  Printing receipt...")
        print(f"Command: {' '.join(cmd)}")
        
        # Run printer and wait for completion
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30,
            cwd=printer_repo
        )
        
        # Print output for debugging
        if result.stdout:
            print(f"[PRINTER STDOUT] {result.stdout}")
        
        if result.stderr:
            print(f"[PRINTER STDERR] {result.stderr}")
        
        if result.returncode != 0:
            print(f"❌ Printer failed with exit code {result.returncode}")
            return False
        
        print("✅ Receipt printed successfully!")
        return True
        
    except subprocess.TimeoutExpired:
        print("❌ Printer timeout after 30 seconds")
        return False
    
    except Exception as e:
        print(f"❌ Error printing receipt: {e}")
        import traceback
        traceback.print_exc()
        return False


# =============================================================================
# FLASK ROUTES
# =============================================================================

@app.route('/')
def index():
    """Serve the main adventure app"""
    return render_template('app.html')

@app.route('/video_feed')
def video_feed():
    """Video streaming route"""
    def generate():
        last_frame = None
        while True:
            frame = camera_client.get_frame()
            
            # Use new frame if available, otherwise use last frame
            if frame is not None:
                last_frame = frame
            
            # If we have a frame to show, encode and send it
            if last_frame is not None:
                display_frame = last_frame
            else:
                # No frame yet - show placeholder
                display_frame = np.zeros((320, 320, 3), dtype=np.uint8)
                cv2.putText(display_frame, "Waiting for camera...", (20, 160),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            
            ret, buffer = cv2.imencode('.jpg', display_frame)
            if not ret:
                time.sleep(0.01)
                continue
            
            frame_bytes = buffer.tobytes()
            
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
            
            time.sleep(0.033)  # ~30 fps
    
    return Response(generate(),
                   mimetype='multipart/x-mixed-replace; boundary=frame')

# =============================================================================
# API ENDPOINTS
# =============================================================================

@app.route('/api/actuator/disabled', methods=['GET'])
def api_get_actuator_disabled():
    """Get actuator disabled state"""
    return jsonify({
        'disabled': actuator_disabled
    })

@app.route('/api/actuator/toggle_disabled', methods=['POST'])
def api_toggle_actuator_disabled():
    """Toggle actuator disabled state (persistent)"""
    global actuator_disabled
    
    try:
        data = request.get_json() or {}
        
        # Toggle or set explicitly
        if 'disabled' in data:
            actuator_disabled = bool(data['disabled'])
        else:
            actuator_disabled = not actuator_disabled
        
        # Save to file for persistence
        try:
            # Ensure directory exists (if file is not in root directory)
            file_dir = os.path.dirname(ACTUATOR_STATE_FILE)
            if file_dir:  # Only create directory if path contains a directory
                os.makedirs(file_dir, exist_ok=True)
            
            with open(ACTUATOR_STATE_FILE, 'w') as f:
                json.dump({'disabled': actuator_disabled}, f)
            print(f"✅ Actuator state saved to file: {ACTUATOR_STATE_FILE}")
            print(f"   State: disabled={actuator_disabled}")
        except Exception as e:
            print(f"⚠️  Failed to save actuator state to file: {e}")
            import traceback
            traceback.print_exc()
        
        status = "disabled" if actuator_disabled else "enabled"
        print(f"🔧 Actuator {status}")
        
        return jsonify({
            'success': True,
            'disabled': actuator_disabled,
            'message': f'Actuator {status}'
        })
        
    except Exception as e:
        print(f"❌ Error toggling actuator state: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/move_actuator', methods=['POST'])
def api_move_actuator():
    """Move actuator to a specific position (0-100)"""
    try:
        data = request.get_json()
        position = data.get('position')
        
        if position is None:
            return jsonify({'error': 'Position value required'}), 400
        
        # Validate position range
        try:
            position = int(position)
            if position < 0 or position > 100:
                return jsonify({'error': 'Position must be between 0 and 100'}), 400
        except (ValueError, TypeError):
            return jsonify({'error': 'Position must be a valid integer'}), 400
        
        print(f"\n🤖 Moving actuator to position: {position}")
        
        # Get control repository path
        control_repo = next((path for path in CONFIG["module_paths"] if "actuator" in path), None)
        
        if not control_repo:
            return jsonify({'error': 'Control repository not found in configuration'}), 500
        
        print(f"✅ Control repo: {control_repo}")
        
        # Check for move_actuator.py script
        move_actuator_script = os.path.join(control_repo, 'move_actuator.py')
        if not os.path.exists(move_actuator_script):
            return jsonify({'error': f'move_actuator.py not found at {move_actuator_script}'}), 500
        
        print(f"✅ Found move_actuator.py")
        
        # Check for virtual environment
        venv_python = os.path.join(control_repo, 'venv', 'bin', 'python')
        if os.path.exists(venv_python):
            cmd = [venv_python, move_actuator_script, str(position), "500"]
            print(f"✅ Using virtual environment")
        else:
            cmd = ['python3', move_actuator_script, str(position), "500"]
            print(f"⚠️  No virtual environment found, using system python3")
        
        print(f"Running: {' '.join(cmd)}")
        
        # Run move_actuator.py with the position argument
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30,
            cwd=control_repo
        )
        
        # Print output for debugging
        if result.stdout:
            print(f"--- STDOUT ---")
            for line in result.stdout.split('\n'):
                if line.strip():
                    print(f"[MOVE_ACTUATOR] {line}")
        
        if result.stderr:
            print(f"--- STDERR ---")
            for line in result.stderr.split('\n'):
                if line.strip():
                    print(f"[MOVE_ACTUATOR] {line}")
        
        if result.returncode != 0:
            print(f"❌ move_actuator.py exited with code {result.returncode}")
            return jsonify({'error': f'Failed to move actuator (exit code: {result.returncode})'}), 500
        
        print(f"✅ Scherm verplaatst naar positie {position}")
        
        return jsonify({
            'success': True,
            'position': position,
            'message': f'Scherm verplaatst naar positie {position}'
        })
        
    except subprocess.TimeoutExpired:
        print(f"❌ Timeout: move_actuator.py took longer than 30 seconds")
        return jsonify({'error': 'Actuator movement timeout'}), 500
    
    except Exception as e:
        print(f"❌ Exception moving actuator: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/start_session', methods=['POST'])
def api_start_session():
    """
    Session start endpoint (deprecated - kept for compatibility).
    
    The camera server now starts automatically after actuator movement
    in run_move_camera(), not here. This endpoint is kept so the frontend
    doesn't break if it still calls it, but it does nothing.
    """
    print("\n⚠️  /api/start_session called but ignored (camera starts after actuator movement)")
    
    return {
        'success': True,
        'message': 'Session will start after actuator movement',
        'pid': None
    }

@app.route('/api/measurement/trigger', methods=['POST'])
def api_trigger_measurement():
    """Trigger measurement via shared memory and run measurement system"""
    
    if not camera_client.connected or camera_client.meta_array is None:
        return {'error': 'Camera not connected'}, 503
    
    data = request.get_json()
    trigger_type = data.get('type', 'game_capture')
    
    print(f"\n🎯 Triggering capture: {trigger_type}")
    
    try:
        # Write capture trigger to shared memory in background thread
        # This will signal camera to capture and then run measurement system
        def do_measurement_capture():
            """Fixed version with auto-advance AND auto-print"""
            try:
                # Add delay before triggering
                time.sleep(0.2)
                
                # Write capture trigger to shared memory
                camera_client.meta_array[5] = 2.0

                # Notify user that capture is in progress - STAY STILL
                print(f"✅ Capture signal sent via shared memory (meta_array[5] = 2.0)")
                socketio.emit('capture_started', {
                    'message': 'Je pose wordt vastgelegd. Blijf stil staan!'
                })
                
                # Wait for camera server to reset meta_array[5] back to 0 when done capturing
                print("⏳ Waiting for camera to capture...")
                timeout = time.time() + 14  # 14 second timeout
                while time.time() < timeout:
                    if camera_client.meta_array[5] == 0.0:
                        # Notify the user that capture is complete and they can relax
                        print(f"✅ Capture complete (meta_array[5] reset to 0)")
                        socketio.emit('capture_complete', {
                            'message': 'Opname voltooid! Je kunt nu ontspannen.'
                        })
                        break
                    time.sleep(0.1)
                else:
                    print("⚠️  Timeout waiting for camera capture signal")
                    socketio.emit('capture_timeout', {
                        'message': 'Het vastleggen duurde te lang. Probeer het opnieuw.'
                    })
                
                # Now run measurement system IN BACKGROUND
                print("📊 Running measurement system in background...")
                
                current_game = session.current_game
                
                def run_measurement_in_background():
                    """Run measurement in background without blocking advancement"""
                    try:
                        success, measurement_data = run_measurement_system('armspan' if current_game == 'parrot' else 'height')
                        
                        if success:
                            # Store measurements
                            session.set_measurements(
                                measurement_data['height_cm'],
                                measurement_data['armspan_cm'],
                                current_game
                            )
                            
                            # Emit measurement complete
                            socketio.emit('measurement_complete', {
                                'game': current_game,
                                'height_cm': measurement_data['height_cm'],
                                'armspan_cm': measurement_data['armspan_cm']
                            })
                            
                            print(f"✅ Measurement complete (background)!")
                            print(f"   Height: {measurement_data['height_cm']:.1f} cm")
                            print(f"   Armspan: {measurement_data['armspan_cm']:.1f} cm")
                        else:
                            socketio.emit('measurement_failed', {
                                'game': current_game,
                                'error': 'Verwerking mislukt'
                            })
                            print("❌ Measurement failed (background)")
                    except Exception as e:
                        print(f"❌ Error in background measurement: {e}")
                        traceback.print_exc()
                        socketio.emit('measurement_failed', {
                            'game': current_game,
                            'error': str(e)
                        })
                
                # Start measurement in background thread (non-blocking)
                measurement_thread = threading.Thread(target=run_measurement_in_background, daemon=True)
                measurement_thread.start()
                
                # Advance to next game IMMEDIATELY (don't wait for measurement)
                if current_game == 'penguin':
                    print("\n🔄 Auto-advancing to parrot game (measurement running in background)...")
                    next_game = 'parrot'
                    
                    # Stop camera - it will be restarted after video3 ends
                    print("  → Stopping camera (will restart after video3 ends)...")
                    if session.camera_process:
                        stop_camera_server(session.camera_process)
                        session.camera_process = None
                    
                    socketio.emit('advance_page', {
                        'from': current_game,
                        'to': next_game,
                        'camera_ready': False
                    })
                        
                elif current_game == 'parrot':
                    print("\n✅ All measurements complete! Playing final video...")
                    
                    # Stop camera - not needed anymore
                    print("  → Stopping camera...")
                    if session.camera_process:
                        stop_camera_server(session.camera_process)
                        session.camera_process = None
                    
                    socketio.emit('advance_page', {
                        'from': current_game,
                        'to': 'receipt',
                        'camera_ready': False
                    })
                    
                    # Print receipt in background
                    def print_receipt_in_background():
                        print("  → Printing receipt in background...")
                        print_success = print_receipt()
                        if print_success:
                            print("✅ Receipt printed successfully!")
                        else:
                            print("⚠️  Receipt printing failed")
                    
                    receipt_thread = threading.Thread(target=print_receipt_in_background, daemon=True)
                    receipt_thread.start()
                    
            except Exception as e:
                print(f"❌ Error during measurement: {e}")
                import traceback
                traceback.print_exc()
                socketio.emit('measurement_failed', {
                    'game': session.current_game,
                    'error': str(e)
                })





        
        # Run in background thread
        measurement_thread = threading.Thread(target=do_measurement_capture, daemon=True)
        measurement_thread.start()
        
        return {
            'success': True,
            'message': 'Capture triggered, measurement system starting',
            'type': trigger_type
        }, 200
        
    except Exception as e:
        print(f"❌ Error triggering capture: {e}")
        return {'error': f'Failed to trigger capture: {e}'}, 500


@app.route('/api/advance/<character>', methods=['POST'])
def api_advance(character):
    """Advance from a game page"""
    if character not in ['penguin', 'parrot']:
        return {'error': 'Invalid character'}, 400
    
    print(f"\n🎮 Advancing from {character} game")
    
    if character == 'penguin':
        print("  → Completed penguin (height)")
        print("  → Next: parrot (armspan)")
        next_game = 'parrot'
    else:
        print("  → Completed parrot (armspan)")
        print("  → All measurements complete")
        next_game = 'receipt'
    
    if next_game != 'receipt':
        print(f"  → Restarting camera for {next_game}...")
        
        def restart_and_notify():
            success = restart_camera_session()
            if success:
                socketio.emit('advance_page', {
                    'from': character,
                    'to': next_game,
                    'camera_ready': True
                })
            else:
                socketio.emit('error', {
                    'message': 'Het opnieuw opstarten van de camera is mislukt',
                    'suggestion': 'Vernieuw de pagina'
                })
        
        restart_thread = threading.Thread(target=restart_and_notify, daemon=True)
        restart_thread.start()
    else:
        socketio.emit('advance_page', {
            'from': character,
            'to': next_game,
            'camera_ready': False
        })
    
    return {
        'success': True,
        'from': character,
        'to': next_game
    }

@app.route('/api/error', methods=['POST'])
def api_error():
    """Show error popup"""
    data = request.get_json() or {}
    message = data.get('message', 'An error occurred')
    suggestion = data.get('suggestion', 'Please try waiting a moment or restarting the system.')

    socketio.emit('show_error', {
        'message': message,
        'suggestion': suggestion
    })
    return {'success': True, 'message': message}

@app.route('/api/status', methods=['GET'])
def api_status():
    """Get current session status"""
    return {
        'user_name': session.user_name,
        'user_age': session.user_age,
        'current_game': session.current_game,
        'measurements': session.measurements,
        'calibration': calibration_data,
        'height_adjustment': height_adjustment_data
    }

@app.route('/api/calibration', methods=['GET'])
def api_calibration_status():
    """Get calibration status and ToF readings"""
    tof_data = {'sensor1': None, 'sensor2': None, 'angle': None}
    if tof_reader is not None:
        d1, d2 = tof_reader.get_distances()
        angle = calculate_angle(d1, d2)
        tof_data = {'sensor1': d1, 'sensor2': d2, 'angle': angle}

    return {
        'is_calibrated': calibration_data.get('is_calibrated', False),
        'calibration_active': calibration_active,
        'stored_values': calibration_data,
        'current_readings': tof_data,
        'tof_available': tof_reader is not None,
        'simulation_enabled': tof_simulation_enabled,
        'simulation_values': {
            'sensor1': tof_simulation_sensor1,
            'sensor2': tof_simulation_sensor2,
            'angle': calculate_angle(tof_simulation_sensor1, tof_simulation_sensor2)
        },
        'sensor_separation': SENSOR_SEPARATION
    }

@app.route('/api/calibration/simulate', methods=['POST'])
def api_toggle_simulation():
    """Toggle ToF simulation mode"""
    global tof_simulation_enabled, tof_simulation_sensor1, tof_simulation_sensor2
    data = request.get_json() or {}

    if 'enabled' in data:
        tof_simulation_enabled = data['enabled']
    else:
        tof_simulation_enabled = not tof_simulation_enabled

    if 'sensor1' in data:
        tof_simulation_sensor1 = float(data['sensor1'])
    if 'sensor2' in data:
        tof_simulation_sensor2 = float(data['sensor2'])

    angle = calculate_angle(tof_simulation_sensor1, tof_simulation_sensor2)
    print(f"ToF simulation: {'enabled' if tof_simulation_enabled else 'disabled'} "
          f"(sensor1={tof_simulation_sensor1:.3f}m, sensor2={tof_simulation_sensor2:.3f}m, angle={angle:.2f}°)")

    return {
        'success': True,
        'simulation_enabled': tof_simulation_enabled,
        'sensor1': tof_simulation_sensor1,
        'sensor2': tof_simulation_sensor2,
        'angle': angle
    }

@app.route('/api/measurements', methods=['GET'])
def api_get_measurements():
    """Get all session measurements"""
    data = session.get_all_data()
    print(f"📊 Measurements requested:")
    print(f"   Name: {data['name']}")
    print(f"   Age: {data['age']}")
    print(f"   Measurements: {data['measurements']}")
    
    return {
        'success': True,
        'name': data['name'],
        'age': data['age'],
        'measurements': data['measurements'],
        'height_cm': data['height_cm'],
        'armspan_cm': data['armspan_cm']
    }

@app.route('/api/receipt', methods=['GET'])
def api_get_receipt():
    """Get receipt data and print"""
    data = session.get_all_data()
    
    # Print the receipt in background thread (don't block response)
    def print_receipt_in_background():
        print_receipt()
    
    thread = threading.Thread(target=print_receipt_in_background, daemon=True)
    thread.start()
    
    return {
        'success': True,
        'data': data,
        'printed': True  # Started printing (actual status unknown)
    }

@app.route('/api/reset', methods=['POST'])
def api_reset():
    """Reset the adventure"""
    if session.camera_process:
        stop_camera_server(session.camera_process)
        session.camera_process = None
    
    session.reset()
    socketio.emit('force_reset')
    return {'success': True}


@app.route('/api/shutdown', methods=['POST'])
def api_shutdown():
    """Shutdown the whole application (admin only - frontend should protect this).

    This will respond immediately and perform cleanup in a background thread,
    then exit the process.
    """
    def _shutdown_bg():
        try:
            print("Shutdown requested via API, running cleanup...")
            cleanup()

        except Exception as e:
            print(f"Error during shutdown cleanup: {e}")
        finally:
            time.sleep(0.5)
            print("Exiting process now.")
            subprocess.run(['killall', 'firefox'])
            subprocess.run(['killall', 'python3'])
            os._exit(0)

    threading.Thread(target=_shutdown_bg, daemon=True).start()
    return jsonify({'success': True, 'message': 'Shutting down'}), 200

# =============================================================================
# WEBSOCKET EVENTS
# =============================================================================

@socketio.on('connect')
def handle_connect():
    print("Client connected")

@socketio.on('disconnect')
def handle_disconnect():
    print("Client disconnected")

@socketio.on('start_adventure')
def handle_start_adventure(data):
    """Handle start button click"""
    print("Starting adventure...")
    
    if session.camera_process is not None:
        emit('error', {'message': 'Sessie is al actief'})
        return

@socketio.on('user_info')
def handle_user_info(data):
    """Receive user info"""
    name = data.get('name', '')
    age = data.get('age', 0)
    session.set_user_info(name, age)

@socketio.on('game_started')
def handle_game_started(data):
    """Game started"""
    global posture_analyzer
    character = data.get('character')
    session.current_game = character
    print(f"🎮 Game started: {character}")
    print(f"   Camera running: {session.camera_process is not None}")
    print(f"   Display running: {display_running}")

    # Set character and arm mode based on character type
    if posture_analyzer is not None:
        if character == 'penguin':
            posture_analyzer.set_character('penguin')
            posture_analyzer.set_arm_mode('arms_down')
        elif character == 'parrot':
            posture_analyzer.set_character('parrot')
            posture_analyzer.set_arm_mode('arms_out')
        else:
            posture_analyzer.set_arm_mode('arms_out')  # Default for other games

@socketio.on('advance_step')
def handle_advance_step(data):
    """Advance to next pose step"""
    global posture_analyzer
    character = data.get('character')
    current_step = data.get('current_step', 1)

    if posture_analyzer is not None:
        new_step = current_step + 1
        if new_step <= 3:
            posture_analyzer.set_step(new_step)
            print(f"📍 Advanced {character} to step {new_step}")
            socketio.emit('step_changed', {
                'character': character,
                'step': new_step
            })
        else:
            print(f"✅ {character} already at final step")

@socketio.on('reset_step')
def handle_reset_step(data):
    """Reset to step 1"""
    global posture_analyzer
    character = data.get('character')

    if posture_analyzer is not None:
        posture_analyzer.set_step(1)
        print(f"🔄 Reset {character} to step 1")
        socketio.emit('step_changed', {
            'character': character,
            'step': 1
        })

@socketio.on('game_stopped')
def handle_game_stopped(data):
    """Game stopped"""
    character = data.get('character')
    print(f"Game stopped: {character}")
    
    # If monkey game stopped, advance to receipt
    if character == 'monkey':
        print("\n✅ Monkey game complete! Advancing to receipt...")
        
        # Emit advance to receipt
        socketio.emit('advance_page', {
            'from': 'monkey',
            'to': 'receipt',
            'camera_ready': False
        })
        
        # Print receipt in background (don't block advancement)
        def print_receipt_in_background():
            print("  → Printing receipt in background...")
            print_success = print_receipt()
            if print_success:
                print("✅ Receipt printed successfully!")
            else:
                print("⚠️  Receipt printing failed")
        
        receipt_thread = threading.Thread(target=print_receipt_in_background, daemon=True)
        receipt_thread.start()
    
    session.current_game = None

def move_actuator_to_position(position):
    """Move actuator to a specific position (0-100)"""
    global actuator_disabled
    
    # Check if actuator is disabled
    if actuator_disabled:
        print("\n" + "=" * 60)
        print("ACTUATOR MOVEMENT DISABLED")
        print("=" * 60)
        print("⚠️  Actuator movement is disabled by admin setting")
        print("✅ Skipping actuator movement")
        print("=" * 60)
        return True
    
    try:
        print("\n" + "=" * 60)
        print(f"MOVING ACTUATOR TO POSITION {position}")
        print("=" * 60)
        
        control_repo = next((path for path in CONFIG["module_paths"] if "actuator" in path), None)
        
        if not control_repo:
            print("❌ No 'actuator' path found in module_paths")
            return False
        
        print(f"✅ Control repo: {control_repo}")
        
        move_actuator_script = os.path.join(control_repo, 'move_actuator.py')
        if not os.path.exists(move_actuator_script):
            print(f"❌ move_actuator.py not found at {move_actuator_script}")
            return False
        
        print(f"✅ Found move_actuator.py")
        
        # Check for virtual environment
        venv_python = os.path.join(control_repo, 'venv', 'bin', 'python')
        if os.path.exists(venv_python):
            cmd = [venv_python, move_actuator_script, str(position), "500"]
            print(f"✅ Using virtual environment")
        else:
            cmd = ['python3', move_actuator_script, str(position), "500"]
            print(f"⚠️  No virtual environment found, using system python3")
        
        print(f"Running: {' '.join(cmd)}")
        
        # Run move_actuator.py and wait for it to complete
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30,
            cwd=control_repo
        )
        
        # Print output for debugging
        if result.stdout:
            print(f"--- STDOUT ---")
            for line in result.stdout.split('\n'):
                if line.strip():
                    print(f"[MOVE_ACTUATOR] {line}")
        
        if result.stderr:
            print(f"--- STDERR ---")
            for line in result.stderr.split('\n'):
                if line.strip():
                    print(f"[MOVE_ACTUATOR] {line}")
        
        if result.returncode != 0:
            print(f"❌ move_actuator.py exited with code {result.returncode}")
            print("=" * 60)
            return False
        
        print(f"✅ Actuator moved to position {position}")
        print("=" * 60)
        return True
        
    except subprocess.TimeoutExpired:
        print(f"❌ Timeout: move_actuator.py took longer than 30 seconds")
        print("=" * 60)
        return False
    
    except Exception as e:
        print(f"❌ Exception moving actuator: {e}")
        import traceback
        traceback.print_exc()
        print("=" * 60)
        return False


@socketio.on('move_camera_down')
def handle_move_camera_down():
    """Move camera down (to home position)"""
    print("=== MOVE CAMERA DOWN REQUEST ===")
    success = move_actuator_to_position(0)
    if success:
        socketio.emit('actuator_movement_complete', {'success': True})
    else:
        socketio.emit('actuator_movement_complete', {'success': False})

@socketio.on('adventure_reset')
def handle_adventure_reset(data):
    """Adventure reset by browser"""
    global calibration_active, calibration_data
    global height_adjustment_active, height_adjustment_data
    global tof_simulation_enabled, tof_simulation_sensor1, tof_simulation_sensor2
    
    print("=== ADVENTURE RESET RECEIVED FROM BROWSER ===")

    if session.camera_process:
        try:
            stop_camera_server(session.camera_process)
        finally:
            session.camera_process = None

    session.reset()
    calibration_active = False
    calibration_data = {'sensor1': None, 'sensor2': None, 'angle': None, 'is_calibrated': False}
    height_adjustment_active = False
    height_adjustment_data = {'height': None, 'threshold': None, 'is_adjusted': False}

    tof_simulation_enabled = False
    tof_simulation_sensor1 = TOF_DEFAULT_SENSOR1
    tof_simulation_sensor2 = TOF_DEFAULT_SENSOR2

    print("Adventure reset complete on server")
    
    # Move camera down after reset
    move_actuator_to_position(0)

@socketio.on('calibration_started')
def handle_calibration_started():
    """Calibration page entered"""
    global calibration_active
    calibration_active = True
    print("Calibration started")

@socketio.on('calibration_confirmed')
def handle_calibration_confirmed(data):
    """Calibration confirmed by user"""
    global calibration_active, calibration_data
    calibration_active = False
    calibration_data['sensor1'] = data.get('sensor1')
    calibration_data['sensor2'] = data.get('sensor2')
    calibration_data['angle'] = data.get('angle')
    calibration_data['is_calibrated'] = True
    angle = calibration_data['angle'] or 0
    print(f"Calibration confirmed: sensor1={calibration_data['sensor1']:.3f}m, sensor2={calibration_data['sensor2']:.3f}m, angle={angle:.2f}°")

@socketio.on('video_ended')
def handle_video_ended(data):
    """Handle video ended event - start camera for penguin or parrot games"""
    video_id = data.get('videoId')
    print(f"\n🎬 Video ended: {video_id}")
    
    # Start camera after video2 (penguin instruction) or video3 (parrot instruction)
    if video_id in ['video2', 'video3']:
        game = 'penguin' if video_id == 'video2' else 'parrot'
        print(f"📸 Starting camera for {game} game...")
        
        def start_camera_for_game():
            try:
                # Stop any existing camera process
                if session.camera_process:
                    print("  → Stopping existing camera...")
                    stop_camera_server(session.camera_process)
                    session.camera_process = None
                    time.sleep(1)
                
                # Start new camera process
                process = start_camera_server()
                if process is None:
                    print(f"❌ Failed to start camera for {game}")
                    socketio.emit('camera_ready', {
                        'success': False,
                        'game': game,
                        'error': 'Failed to start camera'
                    })
                else:
                    session.camera_process = process
                    print(f"✅ Camera started for {game} game")
                    socketio.emit('camera_ready', {
                        'success': True,
                        'game': game,
                        'message': 'Camera klaar'
                    })
            except Exception as e:
                print(f"❌ Error starting camera: {e}")
                import traceback
                traceback.print_exc()
                socketio.emit('camera_ready', {
                    'success': False,
                    'game': game,
                    'error': str(e)
                })
        
        threading.Thread(target=start_camera_for_game, daemon=True).start()

@socketio.on('start_height_measurement')
def handle_start_height_measurement(data):
    """Height adjustment started"""
    global height_adjustment_active, height_adjustment_data
    height_adjustment_active = True
    print("Height measurement started")

    def run_measurement():
        global height_adjustment_active, height_adjustment_data

        try:
            # Step 1: Move actuator first
            print("🤖 Moving actuator to measurement position...")
            
            # Call move_camera.py to move actuator
            success = run_move_camera()
            
            if not success:
                print("❌ Failed to move actuator")
                socketio.emit('actuator_movement_complete', {
                    'success': False,
                    'error': 'Schermbeweging mislukt'
                })
                socketio.emit('height_measurement_complete', {
                    'success': False,
                    'error': 'Schermbeweging mislukt'
                })
                return
            
            print("✅ Actuator movement complete")
            
            # Notify frontend that actuator movement is complete
            socketio.emit('actuator_movement_complete', {
                'success': True,
                'message': 'Schermhoogte aangepast'
            })
            
            # Step 2: Wait a moment for stability
            time.sleep(0.5)
            
            # Camera will be started after video2 ends (via video_ended event)
            # Just emit success so frontend can proceed to video2
            print("✅ Actuator ready - camera will start after video ends")
            socketio.emit('height_measurement_complete', {
                'success': True,
                'message': 'Schermhoogte gereed - camera start na video-opname'
            })

        except Exception as e:
            print(f"Error during height measurement: {e}")
            import traceback
            traceback.print_exc()
            socketio.emit('height_measurement_complete', {
                'success': False,
                'error': str(e)
            })
            socketio.emit('actuator_movement_complete', {
                'success': False,
                'error': str(e)
            })
        finally:
            height_adjustment_active = False

    threading.Thread(target=run_measurement, daemon=True).start()

# =============================================================================
# PYTHON CONTROL FUNCTIONS
# =============================================================================

def advance_game(character, measurement_data=None):
    """Advance from game page"""
    if measurement_data:
        session.set_measurement(character, measurement_data)
        socketio.emit('show_measurement', {
            'character': character,
            'data': measurement_data
        })
    else:
        socketio.emit('advance_page', {
            'character': character
        })
    print(f"Advanced from {character} game")

def show_error(message, suggestion=None):
    """Show error popup"""
    socketio.emit('show_error', {
        'message': message,
        'suggestion': suggestion or "Het avontuur begint opnieuw wanneer je op OK klikt."
    })
    print(f"Showed error: {message}")

def force_reset():
    """Force reset of adventure"""
    global calibration_active, calibration_data
    global height_adjustment_active, height_adjustment_data
    global tof_simulation_enabled, tof_simulation_sensor1, tof_simulation_sensor2

    session.reset()
    calibration_active = False
    calibration_data = {'sensor1': None, 'sensor2': None, 'angle': None, 'is_calibrated': False}
    height_adjustment_active = False
    height_adjustment_data = {'height': None, 'threshold': None, 'is_adjusted': False}

    tof_simulation_enabled = False
    tof_simulation_sensor1 = TOF_DEFAULT_SENSOR1
    tof_simulation_sensor2 = TOF_DEFAULT_SENSOR2

    socketio.emit('force_reset')
    print("Forced adventure reset")

def get_user_data():
    """Get current user data"""
    return {
        'name': session.user_name,
        'age': session.user_age
    }

def get_current_game():
    """Get currently active game"""
    return session.current_game

# =============================================================================
# INITIALIZATION & CLEANUP
# =============================================================================

def initialize_all():
    """Initialize ToF reader and pose detection"""
    global tof_reader, detector, posture_analyzer
    
    # Load actuator state from file
    load_actuator_state()
    
    # Initialize ToF reader
    if TOF_AVAILABLE:
        try:
            tof_reader = ToFReader()
            tof_reader.start()
            print("✅ ToF reader started")
        except Exception as e:
            print(f"⚠️  Failed to initialize ToF reader: {e}")
            tof_reader = None
    else:
        print("⚠️  ToF reader not available - calibration will use simulated data")
    
    # Initialize pose detection (model only, no camera)
    if POSE_DETECTION_AVAILABLE:
        try:
            print("=" * 60)
            print("INITIALIZING POSE DETECTION MODEL (NO CAMERA)")
            print("=" * 60)
            
            detector = PoseDetector(
                model_path="yolo11n-pose.pt",
                use_ncnn=True,
                img_size=320,
                threads=4
            )
            
            posture_analyzer = PostureAnalyzer()
            # DO NOT initialize camera here - will use shared memory from camera server
            
            print("✅ Pose detection model initialized (waiting for camera server)")
        except Exception as e:
            print(f"⚠️  Failed to initialize pose detection: {e}")
            import traceback
            traceback.print_exc()
    else:
        print("⚠️  Pose detection not available")

def open_browser():
    """Open browser"""
    os.environ.setdefault("DISPLAY", ":0")
    os.environ.setdefault("XAUTHORITY", "/home/pi/.Xauthority")


    time.sleep(1.5)
    url = f"http://localhost:{PORT}"
    print(f"Opening Firefox in kiosk mode: {url}")
    subprocess.Popen(['firefox', '--kiosk', url])

def cleanup():
    """Cleanup on exit"""
    global running, tof_reader, pose_camera_client, pose_detection_running
    
    running = False
    pose_detection_running = False
    
    cv2.destroyAllWindows()
    camera_client.disconnect()
    
    # Disconnect pose camera client
    if pose_camera_client is not None:
        try:
            pose_camera_client.disconnect()
            print("✓ Pose camera client disconnected")
        except Exception as e:
            print(f"⚠️  Error disconnecting pose camera client: {e}")
    
    # Stop camera server
    if session.camera_process:
        try:
            print("Stopping camera server...")
            stop_camera_server(session.camera_process)
        finally:
            session.camera_process = None

    # Close ToF reader
    if tof_reader is not None:
        try:
            tof_reader.close()
            print("✓ ToF reader closed")
        except Exception as e:
            print(f"⚠️  Error closing ToF reader: {e}")

    try:
        if os.path.exists(CAMERA_SERVER_PIDFILE):
            os.remove(CAMERA_SERVER_PIDFILE)
    except Exception:
        pass

    print("Cleanup complete")

# =============================================================================
# MAIN
# =============================================================================

def main():
    """Main entry point"""
    global running
    
    try:
        print("=" * 60)
        print("MOVEMENT ADVENTURE SERVER - COMPLETE FIXED VERSION")
        print("=" * 60)
        print("\n📋 FEATURES:")
        print("  • Pose detection with real-time feedback")
        print("  • ToF sensor calibration")
        print("  • Camera-based measurement system")
        print("  • Receipt printing")
        print("\n📋 FLOW:")
        print("  1. Penguin game → Camera captures → Measure height")
        print("  2. Parrot game → Camera captures → Measure armspan")
        print("  3. Receipt → Show both measurements + PRINT RECEIPT")
        print()
        print("⌨️  KEYBOARD CONTROLS:")
        print("  's' - Trigger measurement (in camera display window)")
        print("  'q' - Quit server (in pose detection or camera window)")
        print()
        
        # Initialize all systems
        print("Initializing systems...")
        initialize_all()
        
        # Pose detection thread will be started when camera server is running
        # (not started at startup since it needs shared memory from camera server)
        if POSE_DETECTION_AVAILABLE and detector is not None:
            print("✅ Pose detection ready (will start with camera server)")
        
        # Start ToF broadcast thread
        tof_thread = threading.Thread(target=tof_broadcast_thread, daemon=True)
        tof_thread.start()
        print("✅ ToF broadcast thread started")
        
        # Open browser
        if AUTO_OPEN_BROWSER:
            browser_thread = threading.Thread(target=open_browser, daemon=True)
            browser_thread.start()
        
        print(f"\nServer starting at http://{HOST}:{PORT}")
        print("Press Ctrl+C to stop")
        if ENABLE_DEBUG_WINDOW and POSE_DETECTION_AVAILABLE:
            print("Press 'q' in debug window to quit")
        print()

        # Stop any stale camera server from previous crash
        _stop_stale_camera_server_from_pidfile()
        
        # Start Flask/SocketIO server
        socketio.run(app, host=HOST, port=PORT, debug=False, allow_unsafe_werkzeug=True)
        
    except KeyboardInterrupt:
        print("\nInterrupted by user")
    
    except Exception as e:
        print(f"\nError: {e}")
        import traceback
        traceback.print_exc()
    
    finally:
        cleanup()


# =============================================================================
# EXAMPLE GAME CONTROLLER (Customize this for your measurement logic)
# =============================================================================

class GameController:
    """
    Example class showing how to control the adventure from Python.

    Customize this for your specific measurement logic.

    Usage:
        controller = GameController()

        # In your game loop, when you want to advance:
        controller.complete_game('penguin', {
            'score': 85,
            'posture_rating': 'Good',
            'time': '2:30'
        })
    """

    def __init__(self):
        self.game_start_time = None

    def on_game_start(self, character):
        """Called when a game starts"""
        self.game_start_time = time.time()
        print(f"Game controller: {character} game started")

    def complete_game(self, character, measurement_data):
        """
        Call this when the game should end and show results.

        Args:
            character: 'penguin', 'parrot', or 'monkey'
            measurement_data: dict with your measurement results
        """
        # Calculate game duration
        duration = time.time() - self.game_start_time if self.game_start_time else 0

        # Add duration to measurement data
        measurement_data['duration'] = f"{int(duration)}s"

        # Advance the page with measurement results
        advance_game(character, measurement_data)

        self.game_start_time = None

    def abort_game(self, message):
        """Call this if something goes wrong during the game"""
        show_error(message, "Please try again or reset the adventure.")


if __name__ == "__main__":
    main()