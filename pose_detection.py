import os
# Fix Qt platform plugin error for OpenCV
os.environ['QT_QPA_PLATFORM'] = 'xcb'

import cv2
import numpy as np
import time
from pathlib import Path
from ultralytics import YOLO

KEYPOINT_NAMES = [
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle"
]

SKELETON_CONNECTIONS = [
    (0, 1), (0, 2), (1, 3), (2, 4),
    (5, 6),
    (5, 7), (7, 9),
    (6, 8), (8, 10),
    (5, 11), (6, 12),
    (11, 12),
    (11, 13), (13, 15),
    (12, 14), (14, 16)
]

KEYPOINT_COLOR = (0, 255, 0)
SKELETON_COLOR = (255, 0, 0)
TEXT_COLOR = (0, 255, 255)
PERFECT_COLOR = (0, 255, 0)
WARNING_COLOR = (0, 165, 255)
ERROR_COLOR = (0, 0, 255)

class PostureAnalyzer:
    CONF_THRESHOLD = 0.25
    LEG_ALIGNMENT_THRESHOLD = 8
    HIP_ALIGNMENT_THRESHOLD = 8
    SHOULDER_ALIGNMENT_THRESHOLD = 8
    NECK_TILT_THRESHOLD = 8
    ARM_FOLDED_ANGLE = 120
    ARM_PERFECT_Y_DIFF = 10
    ARM_FULLY_DOWN_Y_DIFF = 40
    ARM_FULLY_DOWN_X_DIFF = 20
    ARM_TOO_DOWN_X_DIFF = 0
    ARM_RAISE_LOWER_Y_DIFF = 20
    # New thresholds for 45-degree positions (parrot steps 1 and 2)
    ARM_45_UP_Y_DIFF = -25      # Target y_diff for arms 45° above horizontal (negative = above)
    ARM_45_DOWN_Y_DIFF = 35     # Target y_diff for arms 45° below horizontal (positive = below)
    ARM_45_TOLERANCE = 15       # Tolerance for 45-degree positions

    NOSE = 0
    LEFT_SHOULDER = 5
    RIGHT_SHOULDER = 6
    LEFT_ELBOW = 7
    RIGHT_ELBOW = 8
    LEFT_WRIST = 9
    RIGHT_WRIST = 10
    LEFT_HIP = 11
    RIGHT_HIP = 12
    LEFT_KNEE = 13
    RIGHT_KNEE = 14
    LEFT_ANKLE = 15
    RIGHT_ANKLE = 16

    def __init__(self,
                conf_threshold=None,
                leg_alignment=None,
                hip_alignment=None,
                shoulder_alignment=None,
                neck_tilt=None,
                arm_folded_angle=None,
                arm_perfect_y=None,
                arm_fully_down_y=None,
                arm_fully_down_x=None,
                arm_too_down_x=None,
                arm_raise_lower_y=None,
                arm_45_up_y=None,
                arm_45_down_y=None,
                arm_45_tolerance=None):
        self.last_analysis = {}
        self.arm_mode = 'arms_out'  # Default mode: 'arms_out' or 'arms_down'
        self.current_step = 1  # Track current step (1, 2, or 3)
        self.character = None  # Track current character ('penguin' or 'parrot')

        self.conf_threshold = conf_threshold if conf_threshold is not None else self.CONF_THRESHOLD
        self.leg_alignment = leg_alignment if leg_alignment is not None else self.LEG_ALIGNMENT_THRESHOLD
        self.hip_alignment = hip_alignment if hip_alignment is not None else self.HIP_ALIGNMENT_THRESHOLD
        self.shoulder_alignment = shoulder_alignment if shoulder_alignment is not None else self.SHOULDER_ALIGNMENT_THRESHOLD
        self.neck_tilt = neck_tilt if neck_tilt is not None else self.NECK_TILT_THRESHOLD
        self.arm_folded_angle = arm_folded_angle if arm_folded_angle is not None else self.ARM_FOLDED_ANGLE
        self.arm_perfect_y = arm_perfect_y if arm_perfect_y is not None else self.ARM_PERFECT_Y_DIFF
        self.arm_fully_down_y = arm_fully_down_y if arm_fully_down_y is not None else self.ARM_FULLY_DOWN_Y_DIFF
        self.arm_fully_down_x = arm_fully_down_x if arm_fully_down_x is not None else self.ARM_FULLY_DOWN_X_DIFF
        self.arm_too_down_x = arm_too_down_x if arm_too_down_x is not None else self.ARM_TOO_DOWN_X_DIFF
        self.arm_raise_lower_y = arm_raise_lower_y if arm_raise_lower_y is not None else self.ARM_RAISE_LOWER_Y_DIFF
        self.arm_45_up_y = arm_45_up_y if arm_45_up_y is not None else self.ARM_45_UP_Y_DIFF
        self.arm_45_down_y = arm_45_down_y if arm_45_down_y is not None else self.ARM_45_DOWN_Y_DIFF
        self.arm_45_tolerance = arm_45_tolerance if arm_45_tolerance is not None else self.ARM_45_TOLERANCE

    def set_arm_mode(self, mode):
        """Set arm position mode: 'arms_out' or 'arms_down'"""
        if mode in ['arms_out', 'arms_down']:
            self.arm_mode = mode
            print(f"🎯 Arm position mode set to: {mode}")
        else:
            print(f"⚠️  Invalid arm mode: {mode}. Using default 'arms_out'")

    def set_character(self, character):
        """Set current character and reset step to 1"""
        if character in ['penguin', 'parrot']:
            self.character = character
            self.current_step = 1
            print(f"🎮 Character set to: {character}, starting at step 1")
        else:
            print(f"⚠️  Unknown character: {character}")

    def set_step(self, step):
        """Set current step (1, 2, or 3)"""
        if step in [1, 2, 3]:
            self.current_step = step
            print(f"📍 Step set to: {step}")
        else:
            print(f"⚠️  Invalid step: {step}. Must be 1, 2, or 3")

    def advance_step(self):
        """Advance to next step, returns True if advanced, False if already at step 3"""
        if self.current_step < 3:
            self.current_step += 1
            print(f"⏩ Advanced to step {self.current_step}")
            return True
        return False

    def get_current_step(self):
        """Get current step number"""
        return self.current_step

    @staticmethod
    def calculate_angle(a, b, c):
        ba = a[:2] - b[:2]
        bc = c[:2] - b[:2]
        cosine_angle = np.dot(ba, bc) / (np.linalg.norm(ba) * np.linalg.norm(bc) + 1e-6)
        angle = np.degrees(np.arccos(np.clip(cosine_angle, -1.0, 1.0)))
        return angle

    def has_confidence(self, points):
        return all(pt[2] >= self.conf_threshold for pt in points)
    
    def _analyze_alignment(self, points, threshold, axis=1, perfect_result="perfect", fail_result="niet goed"):
        if not self.has_confidence(points):
            return "onbekend"
        
        if len(points) == 2:
            diff = abs(points[0][axis] - points[1][axis])
            return perfect_result if diff <= threshold else fail_result
        
        for i in range(len(points) - 1):
            if abs(points[i][axis] - points[i+1][axis]) > threshold:
                return fail_result
        return perfect_result
    
    def _analyze_position_with_ranges(self, primary_point, reference_point, ranges, axis=1):
        diff = primary_point[axis] - reference_point[axis]
        
        for threshold, status in ranges:
            if abs(diff) <= threshold or (threshold < 0 and diff > -threshold) or (threshold > 0 and diff < threshold):
                return status
        
        return "onbekend"

    def analyze_leg_alignment(self, hip, knee, ankle):
        return self._analyze_alignment([hip, knee, ankle], self.leg_alignment, axis=0, 
                                     perfect_result="perfect", fail_result="niet recht")

    def analyze_hips_alignment(self, left_hip, right_hip):
        return self._analyze_alignment([left_hip, right_hip], self.hip_alignment, axis=1, 
                                     perfect_result="perfect", fail_result="niet goed")

    def analyze_arm_position(self, shoulder, elbow, wrist, arm_side='left'):
        """
        Analyze arm position based on current character and step.
        arm_side: 'left' or 'right' - which arm is being analyzed
        """
        if not self.has_confidence([shoulder, elbow, wrist]):
            return "onbekend"

        elbow_angle = self.calculate_angle(shoulder, elbow, wrist)

        if elbow_angle < self.arm_folded_angle:
            return "gebogen"

        x_diff = wrist[0] - shoulder[0]
        y_diff = wrist[1] - shoulder[1]

        # Handle step-based analysis for penguin and parrot
        if self.character == 'penguin':
            return self._analyze_penguin_arm(x_diff, y_diff, arm_side)
        elif self.character == 'parrot':
            return self._analyze_parrot_arm(y_diff)
        else:
            # Default behavior (backwards compatibility)
            if self.arm_mode == 'arms_down':
                return self._analyze_arm_down(x_diff)
            else:
                return self._analyze_arm_horizontal(y_diff)

    def _analyze_arm_down(self, x_diff):
        """Analyze if arm is in down position (along body)"""
        if abs(x_diff) <= self.arm_fully_down_x:
            return "perfect"
        elif x_diff > self.arm_fully_down_x:
            return "lager"  # Need to bring arm closer to body
        else:
            return "onbekend"

    def _analyze_arm_horizontal(self, y_diff):
        """Analyze if arm is in horizontal position"""
        if abs(y_diff) <= self.arm_perfect_y:
            return "perfect"
        elif y_diff > self.arm_fully_down_y:
            return "Te laag"
        elif y_diff > self.arm_raise_lower_y:
            return "hoger"
        elif y_diff <= -self.arm_raise_lower_y:
            return "lager"
        else:
            return "onbekend"

    def _analyze_arm_45_up(self, y_diff):
        """Analyze if arm is 45 degrees above horizontal"""
        # Target: y_diff should be around -35 (wrist above shoulder)
        target = self.arm_45_up_y
        if abs(y_diff - target) <= self.arm_45_tolerance:
            return "perfect"
        elif y_diff > target + self.arm_45_tolerance:
            return "hoger"  # Arm needs to go up more
        else:
            return "lager"  # Arm is too high, lower it

    def _analyze_arm_45_down(self, y_diff):
        """Analyze if arm is 45 degrees below horizontal"""
        # Target: y_diff should be around +35 (wrist below shoulder)
        target = self.arm_45_down_y
        if abs(y_diff - target) <= self.arm_45_tolerance:
            return "perfect"
        elif y_diff < target - self.arm_45_tolerance:
            return "lager"  # Arm needs to go down more
        else:
            return "hoger"  # Arm is too low, raise it

    def _analyze_penguin_arm(self, x_diff, y_diff, arm_side):
        """
        Analyze arm for penguin based on current step.
        Step 1: Only left arm checked - should be horizontal
        Step 2: Only right arm checked - should be horizontal
        Step 3: Both arms should be down
        """
        if self.current_step == 1:
            # Step 1: Only check left arm for horizontal
            if arm_side == 'left':
                return self._analyze_arm_horizontal(y_diff)
            else:
                # Right arm not checked in step 1 - always return perfect
                return "perfect"
        elif self.current_step == 2:
            # Step 2: Only check right arm for horizontal
            if arm_side == 'right':
                return self._analyze_arm_horizontal(y_diff)
            else:
                # Left arm not checked in step 2 - always return perfect
                return "perfect"
        else:
            # Step 3: Both arms should be down
            return self._analyze_arm_down(x_diff)

    def _analyze_parrot_arm(self, y_diff):
        """
        Analyze arm for parrot based on current step.
        Step 1: Both arms should be 45° above horizontal
        Step 2: Both arms should be 45° below horizontal
        Step 3: Both arms should be horizontal
        """
        if self.current_step == 1:
            return self._analyze_arm_45_up(y_diff)
        elif self.current_step == 2:
            return self._analyze_arm_45_down(y_diff)
        else:
            return self._analyze_arm_horizontal(y_diff)

    def analyze_shoulders_alignment(self, left_shoulder, right_shoulder):
        if not self.has_confidence([left_shoulder, right_shoulder]):
            return "onbekend"
        
        y_diff = left_shoulder[1] - right_shoulder[1]
        if abs(y_diff) <= self.shoulder_alignment:
            return "perfect"
        elif y_diff > self.shoulder_alignment:
            return "links lager"
        else:
            return "rechts lager"

    def analyze_neck_tilt(self, nose, left_shoulder, right_shoulder):
        if not self.has_confidence([nose, left_shoulder, right_shoulder]):
            return "onbekend"
        
        mid_shoulder_x = (left_shoulder[0] + right_shoulder[0]) / 2
        x_diff = nose[0] - mid_shoulder_x
        
        if abs(x_diff) <= self.neck_tilt:
            return "perfect"
        elif x_diff < 0:
            return "kantel links"
        else:
            return "kantel rechts"

    def analyze_posture(self, keypoints):
        try:
            if keypoints is None or len(keypoints) < 17:
                return {}
            
            kpts = {
                'nose': keypoints[self.NOSE],
                'left_shoulder': keypoints[self.LEFT_SHOULDER],
                'right_shoulder': keypoints[self.RIGHT_SHOULDER],
                'left_elbow': keypoints[self.LEFT_ELBOW],
                'right_elbow': keypoints[self.RIGHT_ELBOW],
                'left_wrist': keypoints[self.LEFT_WRIST],
                'right_wrist': keypoints[self.RIGHT_WRIST],
                'left_hip': keypoints[self.LEFT_HIP],
                'right_hip': keypoints[self.RIGHT_HIP],
                'left_knee': keypoints[self.LEFT_KNEE],
                'right_knee': keypoints[self.RIGHT_KNEE],
                'left_ankle': keypoints[self.LEFT_ANKLE],
                'right_ankle': keypoints[self.RIGHT_ANKLE]
            }

            analysis = {
                'left_leg': self.analyze_leg_alignment(
                    kpts['left_hip'], kpts['left_knee'], kpts['left_ankle']
                ),
                'right_leg': self.analyze_leg_alignment(
                    kpts['right_hip'], kpts['right_knee'], kpts['right_ankle']
                ),
                'hips': self.analyze_hips_alignment(
                    kpts['left_hip'], kpts['right_hip']
                ),
                'left_arm': self.analyze_arm_position(
                    kpts['left_shoulder'], kpts['left_elbow'], kpts['left_wrist'], 'left'
                ),
                'right_arm': self.analyze_arm_position(
                    kpts['right_shoulder'], kpts['right_elbow'], kpts['right_wrist'], 'right'
                ),
                'shoulders': self.analyze_shoulders_alignment(
                    kpts['left_shoulder'], kpts['right_shoulder']
                ),
                'neck': self.analyze_neck_tilt(
                    kpts['nose'], kpts['left_shoulder'], kpts['right_shoulder']
                ),
                'keypoints': kpts,
                'current_step': self.current_step,
                'character': self.character
            }

            self.last_analysis = analysis
            return analysis
        
        except Exception as e:
            print(f"Error in posture analysis: {e}")
            return {}

    def get_export_data(self):
        if not self.last_analysis:
            return {
                'current_step': self.current_step,
                'character': self.character
            }
        data = {k: v for k, v in self.last_analysis.items() if k != 'keypoints'}
        # Ensure current_step and character are always included
        data['current_step'] = self.current_step
        data['character'] = self.character
        return data

    @staticmethod
    def get_status_color(status):
        if status == "perfect":
            return PERFECT_COLOR
        elif status == "onbekend":
            return TEXT_COLOR
        else:
            return WARNING_COLOR

    def draw_analysis(self, frame, analysis):
        if not analysis:
            cv2.putText(frame, "No posture data", (10, 30),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, TEXT_COLOR, 2)
            return frame

        y_offset = 30
        line_height = 35

        cv2.putText(frame, "POSTURE ANALYSIS", (10, y_offset),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.8, TEXT_COLOR, 2)
        y_offset += line_height + 10

        items = [
            ("Left Arm:", analysis.get('left_arm', 'onbekend')),
            ("Right Arm:", analysis.get('right_arm', 'onbekend')),
            ("Shoulders:", analysis.get('shoulders', 'onbekend')),
            ("Neck:", analysis.get('neck', 'onbekend')),
            ("Hips:", analysis.get('hips', 'onbekend')),
            ("Left Leg:", analysis.get('left_leg', 'onbekend')),
            ("Right Leg:", analysis.get('right_leg', 'onbekend')),
        ]

        for label, status in items:
            color = self.get_status_color(status)
            text = f"{label} {status}"
            cv2.putText(frame, text, (10, y_offset),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
            y_offset += line_height

        return frame


class PoseDetector:
    """High-performance pose detector optimized for Raspberry Pi 5"""

    def __init__(self, model_path="yolo11n-pose.pt", use_ncnn=True, img_size=320, threads=4):
        """
        Initialize pose detector with NCNN optimization

        Args:
            model_path: Path to YOLO11 pose model
            use_ncnn: Use NCNN format for 4x speedup on ARM (mandatory for 30fps)
            img_size: Input resolution (320x320 for best speed)
            threads: Number of CPU threads (4 for Raspberry Pi 5)
        """
        self.img_size = img_size
        self.use_ncnn = use_ncnn
        self.threads = threads
        self.model = None
        self.ncnn_model_path = None

        self._setup_model(model_path)

        self.fps_buffer = []
        self.fps_buffer_size = 30
        self.frame_count = 0

    def _setup_model(self, model_path):
        print("=" * 60)
        print("INITIALIZING YOLO11 POSE DETECTION")
        print("=" * 60)

        if not os.path.exists(model_path):
            print(f"Model not found. Downloading {model_path}...")
            try:
                model = YOLO(model_path)
                print(f"✓ Model downloaded successfully: {model_path}")
            except Exception as e:
                raise RuntimeError(f"Failed to download model: {e}")

        if self.use_ncnn:
            ncnn_dir = Path(model_path).stem + "_ncnn_model"
            self.ncnn_model_path = ncnn_dir

            if not os.path.exists(ncnn_dir):
                print("\nExporting model to NCNN format (one-time conversion)...")
                print("This may take 1-2 minutes...")
                try:
                    model = YOLO(model_path)
                    model.export(
                        format='ncnn',
                        imgsz=self.img_size,
                        half=False
                    )
                    print(f"✓ NCNN model exported to: {ncnn_dir}")
                except Exception as e:
                    raise RuntimeError(f"Failed to export NCNN model: {e}")
            else:
                print(f"✓ Using existing NCNN model: {ncnn_dir}")

            print("\nLoading NCNN model for inference...")
            self.model = YOLO(ncnn_dir, task='pose')
            print("✓ NCNN model loaded successfully")

        else:
            print("\nWARNING: Using PyTorch model (slower than NCNN)")
            self.model = YOLO(model_path)

        print(f"\nConfiguration:")
        print(f"  - Model format: {'NCNN (optimized)' if self.use_ncnn else 'PyTorch'}")
        print(f"  - Input resolution: {self.img_size}x{self.img_size}")
        print(f"  - CPU threads: {self.threads}")
        print("=" * 60)
        print()

    def detect(self, frame):
        try:
            if frame is None or frame.size == 0:
                return None
            
            results = self.model.predict(
                frame,
                imgsz=self.img_size,
                conf=0.25,
                iou=0.45,
                device='cpu',
                verbose=False,
                half=False,
                max_det=10
            )

            return results[0] if results else None
            
        except Exception as e:
            print(f"Pose detection error: {e}")
            return None

    def draw_results(self, frame, results):
        if results is None or results.keypoints is None:
            return frame

        keypoints = results.keypoints.data.cpu().numpy()

        for person_kpts in keypoints:
            for start_idx, end_idx in SKELETON_CONNECTIONS:
                start_point = person_kpts[start_idx]
                end_point = person_kpts[end_idx]

                if start_point[2] > 0.5 and end_point[2] > 0.5:
                    start_pos = (int(start_point[0]), int(start_point[1]))
                    end_pos = (int(end_point[0]), int(end_point[1]))
                    cv2.line(frame, start_pos, end_pos, SKELETON_COLOR, 2)

            for i, kpt in enumerate(person_kpts):
                if kpt[2] > 0.5:
                    x, y = int(kpt[0]), int(kpt[1])
                    cv2.circle(frame, (x, y), 4, KEYPOINT_COLOR, -1)

        return frame

    def print_keypoints(self, results):
        if results is None or results.keypoints is None:
            print("No person detected")
            return

        keypoints = results.keypoints.data.cpu().numpy()

        print("\n" + "=" * 60)
        print(f"DETECTED {len(keypoints)} PERSON(S)")
        print("=" * 60)

        for person_idx, person_kpts in enumerate(keypoints):
            print(f"\nPerson {person_idx + 1}:")
            print("-" * 60)
            for i, kpt in enumerate(person_kpts):
                x, y, conf = kpt[0], kpt[1], kpt[2]
                status = "✓" if conf > 0.5 else "✗"
                print(f"  {status} {i:2d}. {KEYPOINT_NAMES[i]:15s}: "
                      f"({x:6.1f}, {y:6.1f}) conf={conf:.2f}")
        print("=" * 60 + "\n")

    def update_fps(self, elapsed_time):
        fps = 1.0 / elapsed_time if elapsed_time > 0 else 0
        self.fps_buffer.append(fps)

        if len(self.fps_buffer) > self.fps_buffer_size:
            self.fps_buffer.pop(0)

        return sum(self.fps_buffer) / len(self.fps_buffer)


def setup_camera(camera_id=0, width=320, height=320, buffer_size=1):
    """
    Initialize camera with optimized settings for low latency

    Args:
        camera_id: Camera device ID (0 for default)
        width: Frame width (320 for best speed)
        height: Frame height (320 for best speed)
        buffer_size: Buffer size (1 for minimum latency)

    Returns:
        cap: OpenCV VideoCapture object
    """
    print("Initializing camera...")

    # Try to open camera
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
        raise RuntimeError(
            f"Failed to open camera {camera_id}. "
            "Please check camera connection and permissions."
        )

    # Set camera properties for optimal performance
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, buffer_size)  # Critical: minimize latency
    cap.set(cv2.CAP_PROP_FPS, 30)

    # Verify settings
    actual_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    actual_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    print(f"✓ Camera {camera_id} initialized")
    print(f"  - Resolution: {actual_width}x{actual_height}")
    print(f"  - Buffer size: {buffer_size}")
    print()

    return cap


def main():
    """Main execution loop"""
    try:
        # Initialize pose detector with NCNN optimization
        detector = PoseDetector(
            model_path="yolo11n-pose.pt",
            use_ncnn=True,  # Mandatory for 30 fps
            img_size=320,   # Critical for performance
            threads=4       # Use all 4 cores
        )

        # Initialize posture analyzer
        posture_analyzer = PostureAnalyzer()

        # Setup camera with optimized settings
        cap = setup_camera(
            camera_id=0,
            width=320,
            height=320,
            buffer_size=1  # Critical for low latency
        )

        print("Starting pose detection with posture analysis...")
        print("Press 'q' to quit")
        print()

        frame_count = 0

        # Create feedback window
        feedback_width = 400
        feedback_height = 400

        while True:
            start_time = time.time()

            # Capture frame
            ret, frame = cap.read()
            if not ret:
                print("Failed to grab frame")
                break

            # Run pose detection
            results = detector.detect(frame)

            # Draw results on frame
            frame = detector.draw_results(frame, results)

            # Perform posture analysis
            posture_analysis = {}
            if results is not None and results.keypoints is not None:
                keypoints = results.keypoints.data.cpu().numpy()

                # Analyze first detected person
                if len(keypoints) > 0:
                    person_kpts = keypoints[0]  # First person
                    posture_analysis = posture_analyzer.analyze_posture(person_kpts)

            # Create feedback frame
            feedback_frame = np.zeros((feedback_height, feedback_width, 3), dtype=np.uint8)
            feedback_frame = posture_analyzer.draw_analysis(feedback_frame, posture_analysis)

            # Calculate and display FPS
            elapsed_time = time.time() - start_time
            fps = detector.update_fps(elapsed_time)

            # Draw FPS counter on main frame
            fps_text = f"FPS: {fps:.1f}"
            cv2.putText(
                frame, fps_text, (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 1.0, TEXT_COLOR, 2
            )

            # Draw FPS on feedback frame
            cv2.putText(
                feedback_frame, fps_text, (feedback_width - 120, feedback_height - 20),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, TEXT_COLOR, 1
            )

            # Display frames
            cv2.imshow('YOLO11 Pose Detection - Raspberry Pi 5', frame)
            cv2.imshow('Posture Analysis', feedback_frame)

            # Print keypoint coordinates and posture data every 30 frames for debugging
            frame_count += 1
            if frame_count % 30 == 0:
                detector.print_keypoints(results)
                if posture_analysis:
                    print("\nPosture Analysis Results:")
                    print("-" * 60)
                    export_data = posture_analyzer.get_export_data()
                    for key, value in export_data.items():
                        print(f"  {key}: {value}")
                    print("-" * 60 + "\n")

            # Check for quit command
            if cv2.waitKey(1) & 0xFF == ord('q'):
                print("\nShutting down...")
                break

    except KeyboardInterrupt:
        print("\n\nInterrupted by user")

    except Exception as e:
        print(f"\nError: {e}")
        import traceback
        traceback.print_exc()

    finally:
        # Cleanup
        if 'cap' in locals():
            cap.release()
        cv2.destroyAllWindows()
        print("✓ Cleanup complete")


if __name__ == "__main__":
    main()
