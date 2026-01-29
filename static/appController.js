/**
 * Movement Adventure - Application Controller (Integrated Version)
 * Handles page navigation, popups, game integration, and session server launch
 */

// =========================================================================
// SOUND MANAGER FOR POSTURE CORRECTIONS
// =========================================================================

class SoundManager {
    constructor() {
        this.sounds = {};
        this.currentSound = null;
        this.lastPlayedSound = null;
        this.lastPlayTime = 0;
        this.minTimeBetweenSounds = 3000; // Minimum 3 seconds between sound plays
        this.loadSounds();
    }

    loadSounds() {
        // Map posture issues to sound files
        this.soundMap = {
            // Arms
            'left_arm_lower': 'move_left_arm_down.mp3',
            'left_arm_higher': 'move_left_arm_up.mp3',
            'left_arm_raise': 'raise_left_arm.mp3',
            'left_arm_out': 'move_left_arm_out.mp3',
            'right_arm_lower': 'move_right_arm_down.mp3',
            'right_arm_higher': 'move_right_arm_up.mp3',
            'right_arm_raise': 'raise_right_arm.mp3',
            'right_arm_out': 'move_right_arm_out.mp3',
            // Legs
            'left_leg_straight': 'move_left_leg_straight.mp3',
            'right_leg_straight': 'move_right_leg_straight.mp3',

            // Hips
            'hips_straight': 'keep_hips_straight.mp3',

            // Shoulders
            'left_shoulder_down': 'move_left_showder_down.mp3',
            'right_shoulder_down': 'move_right_showder_down.mp3',

            // Neck
            'neck_tilt_left': 'tilt_neck_left.mp3',
            'neck_tilt_right': 'tilt_neck_right.mp3'
        };

        // Preload all sounds
        for (const [key, filename] of Object.entries(this.soundMap)) {
            const audio = new Audio(`/static/sounds/${filename}`);
            audio.preload = 'auto';
            this.sounds[key] = audio;
        }

        console.log('✓ Sound manager initialized with', Object.keys(this.sounds).length, 'sounds');
    }

    playCorrectionSound(postureAnalysis) {
        if (!postureAnalysis) return;

        const now = Date.now();

        // Don't play sounds too frequently
        if (now - this.lastPlayTime < this.minTimeBetweenSounds) {
            return;
        }

        // Find the first correction needed (prioritize in order)
        const corrections = this.getCorrections(postureAnalysis);

        if (corrections.length === 0) {
            // All perfect, stop any playing sound
            this.stopCurrentSound();
            return;
        }

        // Pick the first correction
        const correction = corrections[0];

        // Don't repeat the same sound immediately
        if (correction === this.lastPlayedSound) {
            return;
        }

        // Play the correction sound
        const sound = this.sounds[correction];
        if (sound) {
            this.stopCurrentSound();

            sound.currentTime = 0;
            sound.play().then(() => {
                console.log('🔊 Playing correction:', correction);
                this.currentSound = sound;
                this.lastPlayedSound = correction;
                this.lastPlayTime = now;
            }).catch(err => {
                console.error('Failed to play sound:', err);
            });
        }
    }

    getCorrections(postureAnalysis) {
        const corrections = [];

        // Check left arm
        if (postureAnalysis.left_arm === 'lager') {
            corrections.push('left_arm_lower');
        } else if (postureAnalysis.left_arm === 'hoger') {
            corrections.push('left_arm_higher');
        } else if (postureAnalysis.left_arm === 'Te laag') {
            corrections.push('left_arm_raise');
        } else if (postureAnalysis.left_arm === 'gebogen') {
            corrections.push('left_arm_out');
        }

        // Check right arm
        if (postureAnalysis.right_arm === 'lager') {
            corrections.push('right_arm_lower');
        } else if (postureAnalysis.right_arm === 'hoger') {
            corrections.push('right_arm_higher');
        } else if (postureAnalysis.right_arm === 'Te laag') {
            corrections.push('right_arm_raise');
        } else if (postureAnalysis.right_arm === 'gebogen') {
            corrections.push('right_arm_out');
        }

        // Check legs
        if (postureAnalysis.left_leg === 'niet recht') {
            corrections.push('left_leg_straight');
        }
        if (postureAnalysis.right_leg === 'niet recht') {
            corrections.push('right_leg_straight');
        }

        // Check hips
        if (postureAnalysis.hips === 'niet goed') {
            corrections.push('hips_straight');
        }

        // Check shoulders
        if (postureAnalysis.shoulders === 'links lager') {
            corrections.push('left_shoulder_down');
        } else if (postureAnalysis.shoulders === 'rechts lager') {
            corrections.push('right_shoulder_down');
        }

        // Check neck
        if (postureAnalysis.neck === 'kantel links') {
            corrections.push('neck_tilt_left');
        } else if (postureAnalysis.neck === 'kantel rechts') {
            corrections.push('neck_tilt_right');
        }

        return corrections;
    }

    stopCurrentSound() {
        if (this.currentSound) {
            this.currentSound.pause();
            this.currentSound.currentTime = 0;
            this.currentSound = null;
        }
    }

    reset() {
        this.stopCurrentSound();
        this.lastPlayedSound = null;
        this.lastPlayTime = 0;
    }
}

class AppController {
    constructor() {
        // Sound manager for posture corrections
        this.soundManager = new SoundManager();

        // Game systems for each character
        this.gameSystems = {
            penguin: null,
            parrot: null,
            monkey: null
        };

        // Currently active game
        this.activeGame = null;

        // WebSocket connection
        this.socket = null;

        // Measurement countdown timer
        this.measurementCountdown = null;

        // Calibration state
        this.calibrationActive = false;
        this.calibrationReady = false;

        // Calibration thresholds
        this.calibrationConfig = {
            angleTolerance: 5.0,      // Angle must be within ±5° of 0 to be "perfect"
            angleOkTolerance: 8.0,    // Angle must be within ±8° to be acceptable
            sensorSeparation: 0.71,   // 71 cm between sensors (same as pygame)
            autoConfirmDelay: 2000    // Auto-confirm after 2 seconds of perfect alignment
        };

        // Perfect posture tracking
        this.perfectPostureCount = 0;
        this.perfectPostureThreshold = 1;  // Number of consecutive frames (at ~30fps = 1 second)
        this.measurementTriggered = false;
        this.perfectPostureTimer = null;

        // Step tracking for multi-step pose sequences
        this.currentStep = 1;
        this.maxSteps = 3;

        // Loading screen state
        this.waitingForMeasurement = false;
        this.currentMeasurementGame = null;

        // Current calibration values
        this.currentAngle = null;
        this.calibrationAutoConfirmTimer = null;
        // Session server status
        this.sessionServerRunning = false;

        // Reset flag to track adventure reset movements
        this.isResetting = false;

        // Monkey game timer (auto-advance since no camera/pose detection)
        this.monkeyGameTimer = null;
        this.monkeyGameDuration = 15000; // 15 seconds for monkey game

        // Initialize
        this.init();
    }

    // =========================================================================
    // INITIALIZATION
    // =========================================================================

    init() {
        console.log('Initializing Movement Adventure...');

        this.connectWebSocket();
        this.bindEventListeners();
        this.initPostureGrids();

        // Show start page
        this.showPage('start');

        console.log('Movement Adventure initialized');
    }

    // =========================================================================
    // WEBSOCKET CONNECTION
    // =========================================================================

    connectWebSocket() {
        console.log('Connecting to WebSocket server...');
        this.socket = io.connect(location.origin);
        AppState.setSocket(this.socket);

        this.socket.on('connect', () => {
            console.log('Connected to server');
            this.updateAllConnectionStatuses(true);
        });

        this.socket.on('disconnect', () => {
            console.log('Disconnected from server');
            this.updateAllConnectionStatuses(false);
        });

        // Session server started confirmation
        this.socket.on('session_started', (data) => {
            console.log('Session server started:', data);
            this.sessionServerRunning = true;
        });

        // Pose data from Python
        this.socket.on('pose_data', (data) => {
            this.handlePoseData(data);

            // Play correction sounds if pose is not perfect
            if (data.posture && this.activeGame) {
                this.soundManager.playCorrectionSound(data.posture);
            }
        });

        // Command from Python to advance page
        this.socket.on('advance_page', (data) => {
            console.log('Received advance_page command:', data);
            this.handleAdvancePage(data);
        });

        // Command from Python to show measurement results
        this.socket.on('show_measurement', (data) => {
            console.log('Received show_measurement:', data);
            this.showMeasurementPopup(data);
        });

        // Measurement complete from Python - store the actual measurements
        this.socket.on('measurement_complete', (data) => {
            console.log('Received measurement_complete:', data);
            const game = data.game;

            // Store measurements based on the game
            if (game === 'penguin' && data.height_cm) {
                AppState.setMeasurement('penguin', {
                    height_cm: data.height_cm,
                    timestamp: Date.now()
                });
                console.log(`Stored penguin height: ${data.height_cm} cm`);
            } else if (game === 'parrot' && data.armspan_cm) {
                AppState.setMeasurement('parrot', {
                    armspan_cm: data.armspan_cm,
                    timestamp: Date.now()
                });
                console.log(`Stored parrot armspan: ${data.armspan_cm} cm`);
            }

            // If we're waiting for this measurement, hide loading screen immediately
            if (this.waitingForMeasurement && this.currentMeasurementGame === game) {
                console.log(`Measurement complete for ${game}, hiding loading screen...`);

                // Hide the loading screen immediately
                this.hideLoadingScreen();
                this.waitingForMeasurement = false;
                this.currentMeasurementGame = null;

                // Determine next page (skip monkey game - go directly to final video after parrot)
                const nextPageMap = {
                    'penguin': 'video3',
                    'parrot': 'video5'
                };
                const nextPage = nextPageMap[game];

                if (nextPage) {
                    // Show the video page and play
                    this.showPage(nextPage);
                    if (nextPage.startsWith('video')) {
                        this.playVideo(nextPage);
                    }
                }
            }
        });

        // Command from Python to show error
        this.socket.on('show_error', (data) => {
            console.log('Received show_error:', data);
            this.showErrorPopup(data.message, data.suggestion);
        });

        // Command from Python to reset
        this.socket.on('force_reset', () => {
            console.log('Received force_reset command');
            this.resetAdventure();
        });

        // ToF sensor data for calibration
        this.socket.on('tof_data', (data) => {
            if (this.calibrationActive) {
                this.handleToFData(data);
            }
        });

        // Height measurement complete
        this.socket.on('height_measurement_complete', (data) => {
            console.log('Height measurement complete:', data);
            this.handleHeightMeasurementComplete(data);
        });

        // Actuator movement complete
        this.socket.on('actuator_movement_complete', (data) => {
            console.log('Actuator movement complete:', data);
            this.handleActuatorMovementComplete(data);
        });

        // Error from server
        this.socket.on('error', (data) => {
            console.error('Server error:', data);
            this.showErrorPopup(data.message || 'Server error occurred');
        });

        // Step changed event from server
        this.socket.on('step_changed', (data) => {
            console.log('Step changed:', data);
            this.currentStep = data.step;
            this.updateStepIndicator(data.character, data.step);
        });

        // Capture started - notify user to stay still
        this.socket.on('capture_started', (data) => {
            console.log('Capture started:', data);
            this.showCaptureNotification('stay_still', data.message);
        });

        // Capture complete - notify user to relax
        this.socket.on('capture_complete', (data) => {
            console.log('Capture complete:', data);
            this.showCaptureNotification('capture_done', data.message);
        });

        // Capture timeout - notify user
        this.socket.on('capture_timeout', (data) => {
            console.log('Capture timeout:', data);
            this.showCaptureNotification('timeout', data.message);
        });
    }

    updateAllConnectionStatuses(connected) {
        const statusElements = document.querySelectorAll('.connection-status');
        statusElements.forEach(el => {
            el.className = 'connection-status ' + (connected ? 'connected' : 'disconnected');
            el.textContent = connected ? 'Verbonden' : 'Niet verbonden';
        });
    }

    async startSessionServer() {
        console.log('Starting session server...');

        try {
            // Show loading state
            // this.showLoadingOverlay('Starting measurement system...');

            // Tell server to start session_server.py
            // this.socket.emit('start_adventure', {
            //     timestamp: Date.now()
            // });

            await this.waitForSessionStart(10000);
            return true;

        } catch (error) {
            console.error('Failed to start session server:', error);
            this.showErrorPopup(
                'Het meetsysteem kon niet worden gestart.',
                'Controleer of de camera is aangesloten en probeer het opnieuw.'
            );
            return false;
        }
    }

    waitForSessionStart(timeout) {
        return new Promise((resolve, reject) => {
            const timeoutId = setTimeout(() => {
                reject(new Error('Session start timeout'));
            }, timeout);

            const checkInterval = setInterval(() => {
                if (this.sessionServerRunning) {
                    clearTimeout(timeoutId);
                    clearInterval(checkInterval);
                    resolve();
                }
            }, 100);
        });
    }

    // =========================================================================
    // EVENT LISTENERS
    // =========================================================================

    bindEventListeners() {
        // Start button - Just show permission popup (camera starts later after actuator moves)
        document.getElementById('btn-start').addEventListener('click', async () => {
            console.log('Start button clicked - showing permission popup');
            this.showPermissionPopup();
        });

        // Permission popup buttons
        document.getElementById('btn-permission-yes').addEventListener('click', () => {
            this.hidePopup('popup-permission');
            this.showPage('calibration');
        });

        document.getElementById('btn-permission-no').addEventListener('click', () => {
            this.hidePopup('popup-permission');
            // Stay on start page
        });

        // User info submit button
        document.getElementById('btn-submit-info').addEventListener('click', () => {
            this.handleUserInfoSubmit();
        });

        // Confirm info popup buttons
        document.getElementById('btn-confirm-yes').addEventListener('click', () => {
            this.hidePopup('popup-confirm-info');
            this.showPage('height-adjustment');
        });

        document.getElementById('btn-confirm-no').addEventListener('click', () => {
            this.hidePopup('popup-confirm-info');
            // Stay on user info page
        });

        // Reset buttons on game pages
        ['calibration', 'userInfo', 'height-adjustment', 'penguin', 'parrot', 'monkey'].forEach(page => {
            const resetBtn = document.getElementById(`reset-${page}`);
            if (resetBtn) {
                resetBtn.addEventListener('click', () => {
                    this.showResetConfirmation();
                });
            }
        });

        // Height adjustment GO button
        document.getElementById('btn-height-go').addEventListener('click', () => {
            this.startHeightAdjustment();
        });

        // Calibration confirm button
        document.getElementById('btn-calibration-confirm').addEventListener('click', () => {
            this.confirmCalibration();
        });

        // Reset confirmation popup buttons
        document.getElementById('btn-reset-yes').addEventListener('click', () => {
            this.hidePopup('popup-reset');
            this.resetAdventure();
        });

        document.getElementById('btn-reset-no').addEventListener('click', () => {
            this.hidePopup('popup-reset');
        });

        // Results page reset button
        document.getElementById('btn-reset-adventure').addEventListener('click', () => {
            this.showResetConfirmation();
        });

        // Error popup dismiss - restart adventure
        document.getElementById('btn-error-dismiss').addEventListener('click', () => {
            this.hidePopup('popup-error');
            this.resetAdventure();
        });

        // Admin button on start screen
        document.getElementById('btn-admin').addEventListener('click', () => {
            this.showAdminPasswordPopup();
        });

        // Admin password popup buttons
        document.getElementById('btn-admin-submit').addEventListener('click', () => {
            this.handleAdminPasswordSubmit();
        });

        document.getElementById('btn-admin-cancel').addEventListener('click', () => {
            this.hidePopup('popup-admin-password');
            document.getElementById('admin-password-input').value = '';
            document.getElementById('admin-error-text').style.display = 'none';
        });

        // Enter key on admin password
        document.getElementById('admin-password-input').addEventListener('keypress', (e) => {
            if (e.key === 'Enter') {
                this.handleAdminPasswordSubmit();
            }
        });

        // Admin page buttons
        document.getElementById('btn-close-admin').addEventListener('click', () => {
            this.showPage('start');
        });

        // Stop toggle
        document.getElementById('stop-toggle').addEventListener('change', (e) => {
            this.handleStopToggle(e.target.checked);
        });

        // Actuator disable toggle
        document.getElementById('actuator-disable-toggle').addEventListener('change', (e) => {
            this.handleActuatorDisableToggle(e.target.checked);
        });

        // Move actuator button
        document.getElementById('btn-move-actuator').addEventListener('click', () => {
            this.handleMoveActuator();
        });

        // Enter key on actuator input
        document.getElementById('actuator-position-input').addEventListener('keypress', (e) => {
            if (e.key === 'Enter') {
                this.handleMoveActuator();
            }
        });

        // Video ended events
        ['video1', 'video2', 'video3', 'video4', 'video5'].forEach(videoId => {
            const video = document.getElementById(videoId);
            if (video) {
                video.addEventListener('ended', () => {
                    this.handleVideoEnded(videoId);
                });
            }
        });

        // Enter key on input fields
        document.getElementById('input-name').addEventListener('keypress', (e) => {
            if (e.key === 'Enter') {
                document.getElementById('input-age').focus();
            }
        });

        document.getElementById('input-age').addEventListener('keypress', (e) => {
            if (e.key === 'Enter') {
                this.handleUserInfoSubmit();
            }
        });

        // Measurement trigger buttons (for testing - can be removed in production)
        this.addMeasurementTriggers();
    }

    addMeasurementTriggers() {
        // Add hidden buttons for triggering measurements (for testing)
        // These could be triggered by posture detection or other logic
        const measurementButtons = document.createElement('div');
        measurementButtons.style.position = 'fixed';
        measurementButtons.style.bottom = '10px';
        measurementButtons.style.right = '10px';
        measurementButtons.style.display = 'none'; // Hide by default
        measurementButtons.id = 'measurement-triggers';
        measurementButtons.innerHTML = `
            <button onclick="appController.triggerMeasurement('height')" style="margin: 5px;">
                Trigger Height
            </button>
            <button onclick="appController.triggerMeasurement('armspan')" style="margin: 5px;">
                Trigger Armspan
            </button>
        `;
        document.body.appendChild(measurementButtons);
    }

    resetPerfectPostureTracking() {
        console.log('Resetting perfect posture tracking');
        this.perfectPostureCount = 0;
        this.measurementTriggered = false;
        this.currentStep = 1;
        if (this.perfectPostureTimer) {
            clearTimeout(this.perfectPostureTimer);
            this.perfectPostureTimer = null;
        }
        // Don't clear waitingForMeasurement here - let measurement_complete event handle it

        // Reset step on server
        if (this.socket && this.socket.connected && this.activeGame) {
            this.socket.emit('reset_step', { character: this.activeGame });
        }

        // Reset UI indicators for the current game
        if (this.activeGame) {
            this.updateStepIndicator(this.activeGame, 1);
            this.updateStickFigure(this.activeGame, 1);
        }
    }

    async captureGamePose(character) {
        console.log(`📸 Capturing pose for ${character} game...`);
        const btn = document.getElementById(`btn-capture-${character}`);

        // Disable button during capture
        if (btn) {
            btn.disabled = true;
            btn.textContent = '⏳ CAPTURING...';
        }

        try {
            const response = await fetch('/api/measurement/trigger', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ type: 'game_capture' })
            });
            const data = await response.json();
            console.log('Pose captured:', data);

            // Show success feedback
            if (btn) {
                btn.textContent = '✅ CAPTURED!';
            }

            // For penguin and parrot, show loading screen and wait for measurement
            if (character === 'penguin' || character === 'parrot') {
                this.waitingForMeasurement = true;
                this.currentMeasurementGame = character;
                this.showLoadingScreen(`Verwerking van ${character === 'penguin' ? 'lengte' : 'spanwijdte'} meting...`);
            } else {
                // For monkey or other games, reset button after delay
                setTimeout(() => {
                    if (btn) {
                        btn.textContent = '📸 CAPTURE POSE';
                        btn.disabled = false;
                    }
                }, 2000);
            }

            return data;
        } catch (error) {
            console.error('Failed to capture pose:', error);

            // Show error feedback
            if (btn) {
                btn.textContent = '❌ FAILED!';
                setTimeout(() => {
                    btn.textContent = '📸 CAPTURE POSE';
                    btn.disabled = false;
                }, 2000);
            }
            throw error;
        }
    }

    async triggerMeasurement(type) {
        console.log(`Triggering ${type} measurement...`);
        try {
            const response = await fetch('/api/measurement/trigger', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ type: type })
            });
            const data = await response.json();
            console.log('Measurement triggered:', data);
            return data;
        } catch (error) {
            console.error('Failed to trigger measurement:', error);
            throw error;
        }
    }

    // =========================================================================
    // PAGE NAVIGATION
    // =========================================================================

    showPage(pageName) {
        console.log('Navigating to page:', pageName);

        // Hide all pages
        document.querySelectorAll('.page').forEach(page => {
            page.classList.remove('active');
        });

        // Show target page
        const targetPage = document.getElementById(`page-${pageName}`);
        if (targetPage) {
            targetPage.classList.add('active');
            AppState.navigateTo(pageName);

            // Handle page-specific initialization
            this.onPageEnter(pageName);
        } else {
            console.error('Page not found:', pageName);
        }
    }

    onPageEnter(pageName) {
        // Stop any active game when leaving
        if (this.activeGame && !['penguin', 'parrot', 'monkey'].includes(pageName)) {
            this.stopGame();
        }

        switch (pageName) {
            case 'start':
                AppState.clearAutoResetTimer();
                this.calibrationActive = false;
                break;

            case 'calibration':
                this.startCalibration();
                break;

            case 'userInfo':
                // Clear inputs
                document.getElementById('input-name').value = '';
                document.getElementById('input-age').value = '';
                document.getElementById('age-error').classList.add('hidden');
                break;

            case 'height-adjustment':
                // Reset height adjustment displays
                const heightInstructions = document.getElementById('height-instructions');
                const heightTitle = document.querySelector('.height-adjustment-title');
                const countdownDisplay = document.getElementById('countdown-display');
                const measuringDisplay = document.getElementById('measuring-display');
                const calculatingDisplay = document.getElementById('calculating-display');
                const actuatorDisplay = document.getElementById('actuator-display');
                const heightStatusMessage = document.getElementById('height-status-message');
                const heightGoButton = document.getElementById('btn-height-go');

                if (heightInstructions) heightInstructions.classList.remove('hidden');
                if (heightTitle) heightTitle.classList.remove('hidden');
                if (countdownDisplay) countdownDisplay.classList.add('hidden');
                if (measuringDisplay) measuringDisplay.classList.add('hidden');
                if (calculatingDisplay) calculatingDisplay.classList.add('hidden');
                if (actuatorDisplay) actuatorDisplay.classList.add('hidden');
                if (heightStatusMessage) heightStatusMessage.classList.remove('hidden');
                if (heightGoButton) {
                    heightGoButton.disabled = false;
                    heightGoButton.classList.remove('hidden');
                }
                break;

            case 'penguin':
                this.resetPerfectPostureTracking();
                this.startGame('penguin');
                break;

            case 'parrot':
                this.resetPerfectPostureTracking();
                this.startGame('parrot');
                break;

            case 'monkey':
                this.resetPerfectPostureTracking();
                this.startGame('monkey');
                // Start auto-advance timer for monkey game (no camera/pose detection)
                this.startMonkeyGameTimer();
                break;

            case 'results':
                this.displayResults();
                // Start 5-minute auto-reset timer
                AppState.startAutoResetTimer(() => {
                    this.resetAdventure();
                });
                break;
        }
    }

    // =========================================================================
    // VIDEO HANDLING
    // =========================================================================

    playVideo(videoId) {
        const video = document.getElementById(videoId);
        if (video) {
            video.currentTime = 0;
            video.play().catch(err => {
                console.log('Video autoplay failed, user interaction may be required:', err);
            });
        }
    }

    handleVideoEnded(videoId) {
        console.log('Video ended:', videoId);

        const nextPageMap = {
            'video1': 'userInfo',
            'video2': 'penguin',
            'video3': 'parrot',
            'video4': 'monkey',
            'video5': 'results'
        };

        // For penguin and parrot videos, notify backend to start camera
        if (videoId === 'video2' || videoId === 'video3') {
            console.log(`Notifying backend that ${videoId} ended - camera should start`);
            if (this.socket && this.socket.connected) {
                this.socket.emit('video_ended', { videoId: videoId });
            }
        }

        const nextPage = nextPageMap[videoId];
        if (nextPage) {
            this.showPage(nextPage);
        }
    }

    // =========================================================================
    // USER INFO HANDLING
    // =========================================================================

    handleUserInfoSubmit() {
        const nameInput = document.getElementById('input-name');
        const ageInput = document.getElementById('input-age');
        const ageError = document.getElementById('age-error');

        const name = nameInput.value.trim();
        const age = ageInput.value;

        // Validate name
        if (!AppState.validateName(name)) {
            nameInput.focus();
            return;
        }

        // Validate age
        if (!AppState.validateAge(age)) {
            ageError.classList.remove('hidden');
            ageInput.focus();
            return;
        }

        ageError.classList.add('hidden');

        // Store data
        AppState.setUserData(name, age);

        // Send to Python
        if (this.socket && this.socket.connected) {
            this.socket.emit('user_info', {
                name: name,
                age: parseInt(age, 10)
            });
        }

        // Show confirmation popup
        this.showConfirmInfoPopup(name, age);
    }

    showConfirmInfoPopup(name, age) {
        document.getElementById('confirm-name').textContent = name;
        document.getElementById('confirm-age').textContent = age;
        this.showPopup('popup-confirm-info');
    }

    // =========================================================================
    // LOADING SCREEN MANAGEMENT
    // =========================================================================

    showLoadingScreen(message = 'Bezig met verwerken...') {
        const loadingOverlay = document.getElementById('loading-overlay');
        const loadingText = document.querySelector('.loading-text');

        if (loadingText) {
            loadingText.textContent = message;
        }

        if (loadingOverlay) {
            loadingOverlay.classList.remove('hidden');
            console.log('Loading screen shown:', message);
        }
    }

    hideLoadingScreen() {
        const loadingOverlay = document.getElementById('loading-overlay');

        if (loadingOverlay) {
            loadingOverlay.classList.add('hidden');
            console.log('Loading screen hidden');
        }
    }

    // =========================================================================
    // POPUP MANAGEMENT
    // =========================================================================

    showPopup(popupId) {
        const popup = document.getElementById(popupId);
        if (popup) {
            popup.classList.remove('hidden');
        }
    }

    hidePopup(popupId) {
        const popup = document.getElementById(popupId);
        if (popup) {
            popup.classList.add('hidden');
        }
    }

    showPermissionPopup() {
        this.showPopup('popup-permission');
    }

    showResetConfirmation() {
        this.showPopup('popup-reset');
    }

    showErrorPopup(message, suggestion) {
        // Hide loading screen if it's showing
        this.hideLoadingScreen();
        this.waitingForMeasurement = false;
        this.currentMeasurementGame = null;

        document.getElementById('error-message').textContent = message || 'Er is een fout opgetreden.';
        document.getElementById('error-suggestion').textContent = suggestion || 'Het avontuur begint opnieuw wanneer je op OK klikt.';
        this.showPopup('popup-error');
    }

    showMeasurementPopup(data) {
        const character = data.character;
        const measurementData = data.data;

        // Store measurement
        AppState.setMeasurement(character, measurementData);

        // Format measurement display
        let displayHtml = '';
        if (typeof measurementData === 'object') {
            for (const [key, value] of Object.entries(measurementData)) {
                displayHtml += `<p><strong>${key}:</strong> ${value}</p>`;
            }
        } else {
            displayHtml = `<p>${measurementData}</p>`;
        }

        document.getElementById('measurement-display').innerHTML = displayHtml;

        // Show popup
        this.showPopup('popup-measurement');

        // Start countdown
        let countdown = 5;
        const countdownEl = document.getElementById('measurement-countdown');
        countdownEl.textContent = countdown;

        this.measurementCountdown = setInterval(() => {
            countdown--;
            countdownEl.textContent = countdown;

            if (countdown <= 0) {
                clearInterval(this.measurementCountdown);
                this.hidePopup('popup-measurement');

                // Advance to next page
                const nextPageMap = {
                    'penguin': 'video3',
                    'parrot': 'video4',
                    'monkey': 'video5'
                };

                const nextPage = nextPageMap[character];
                if (nextPage) {
                    this.showPage(nextPage);
                    this.playVideo(nextPage);
                }
            }
        }, 1000);
    }

    showCaptureNotification(type, message) {
        // Create or update the capture notification element
        let notificationEl = document.getElementById('capture-notification');

        if (!notificationEl) {
            notificationEl = document.createElement('div');
            notificationEl.id = 'capture-notification';
            notificationEl.style.cssText = `
                position: fixed;
                top: 50%;
                left: 50%;
                transform: translate(-50%, -50%);
                background-color: rgba(0, 0, 0, 0.9);
                color: white;
                padding: 60px 80px;
                border-radius: 10px;
                font-size: 48px;
                font-weight: bold;
                text-align: center;
                z-index: 10000;
                min-width: 800px;
                box-shadow: 0 4px 20px rgba(0, 0, 0, 0.5);
            `;
            document.body.appendChild(notificationEl);
        }

        // Set icon and styling based on notification type
        let emoji = '';
        let bgColor = 'rgba(0, 0, 0, 0.9)';
        let displayTime = 3000; // Default 3 seconds

        if (type === 'stay_still') {
            emoji = '🎥';
            bgColor = 'rgba(230, 126, 34, 0.95)'; // Orange
            displayTime = 5000; // Show for 5 seconds
        } else if (type === 'capture_done') {
            emoji = '✅';
            bgColor = 'rgba(46, 204, 113, 0.95)'; // Green
            displayTime = 2000; // Show for 2 seconds
        } else if (type === 'timeout') {
            emoji = '⚠️';
            bgColor = 'rgba(231, 76, 60, 0.95)'; // Red
            displayTime = 3000; // Show for 3 seconds
        }

        notificationEl.style.backgroundColor = bgColor;
        notificationEl.innerHTML = `<div>${emoji} ${message}</div>`;
        notificationEl.style.display = 'block';

        // Auto-hide after specified time
        setTimeout(() => {
            notificationEl.style.display = 'none';
        }, displayTime);
    }

    // =========================================================================
    // ADMIN FUNCTIONALITY
    // =========================================================================

    showAdminPasswordPopup() {
        this.showPopup('popup-admin-password');
        // Focus on password input
        setTimeout(() => {
            document.getElementById('admin-password-input').focus();
        }, 100);
    }

    handleAdminPasswordSubmit() {
        const passwordInput = document.getElementById('admin-password-input');
        const errorText = document.getElementById('admin-error-text');
        const password = passwordInput.value;

        // Simple password check (you can change this password)
        const correctPassword = 'bobi';

        if (password === correctPassword) {
            // Correct password - show admin page
            this.hidePopup('popup-admin-password');
            passwordInput.value = '';
            errorText.style.display = 'none';
            this.showAdminPage();
        } else {
            // Wrong password - show error
            errorText.style.display = 'block';
            passwordInput.value = '';
            passwordInput.focus();
        }
    }

    async showAdminPage() {
        this.showPage('admin');
        // Load actuator disable state
        await this.loadActuatorDisableState();
    }

    async loadActuatorDisableState() {
        try {
            const response = await fetch('/api/actuator/disabled');
            const data = await response.json();

            const toggle = document.getElementById('actuator-disable-toggle');
            toggle.checked = data.disabled;
            this.updateActuatorDisableStatus(data.disabled);
        } catch (error) {
            console.error('Failed to load actuator state:', error);
        }
    }

    async handleStopToggle(disabled) {
        try {
            const response = await fetch('/api/shutdown', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ disabled: disabled })
            });
            if (!response.ok) {
                alert('Shutdown request failed.');
            }
        } catch (error) {
            console.error('Failed to request shutdown:', error);
        }
    }

    async handleActuatorDisableToggle(disabled) {
        try {
            const response = await fetch('/api/actuator/toggle_disabled', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ disabled: disabled })
            });

            const data = await response.json();

            if (data.success) {
                this.updateActuatorDisableStatus(data.disabled);
                console.log('Actuator state updated:', data.message);
            } else {
                // Revert toggle on error
                document.getElementById('actuator-disable-toggle').checked = !disabled;
                alert('Failed to update actuator state');
            }
        } catch (error) {
            console.error('Failed to toggle actuator:', error);
            // Revert toggle on error
            document.getElementById('actuator-disable-toggle').checked = !disabled;
            alert('Failed to communicate with server');
        }
    }

    updateActuatorDisableStatus(disabled) {
        const statusBadge = document.getElementById('actuator-disable-status');
        if (disabled) {
            statusBadge.className = 'admin-status-badge disabled';
            statusBadge.textContent = '⚠️ Schermhoogte Beweging Uit';
        } else {
            statusBadge.className = 'admin-status-badge enabled';
            statusBadge.textContent = '✓ Schermhoogte Beweging Aan';
        }
    }

    async handleMoveActuator() {
        const input = document.getElementById('actuator-position-input');
        const statusDiv = document.getElementById('actuator-status');
        const button = document.getElementById('btn-move-actuator');

        const position = parseInt(input.value);

        // Validate input
        if (isNaN(position) || position < 0 || position > 100) {
            statusDiv.textContent = '❌ Voer een waarde in tussen 0 en 100';
            statusDiv.style.color = '#ff6b6b';
            return;
        }

        // Disable button and show loading
        button.disabled = true;
        statusDiv.textContent = `🔄 Scherm naar de juiste hoogte verplaatsen ${position}...`;
        statusDiv.style.color = '#ffa502';

        try {
            const response = await fetch('/api/move_actuator', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({ position })
            });

            if (!response.ok) {
                // Try to parse error message from response
                let errorMessage = 'Onbekende fout';
                try {
                    const errorData = await response.json();
                    errorMessage = errorData.error || errorMessage;
                } catch (e) {
                    errorMessage = `Server error (${response.status})`;
                }
                statusDiv.textContent = `❌ Error: ${errorMessage}`;
                statusDiv.style.color = '#ff6b6b';
                return;
            }

            const result = await response.json();

            if (result.success) {
                statusDiv.textContent = `✅ ${result.message}`;
                statusDiv.style.color = '#2ed573';
            } else {
                statusDiv.textContent = `❌ Error: ${result.error || 'Unknown error'}`;
                statusDiv.style.color = '#ff6b6b';
            }
        } catch (error) {
            console.error('Error moving actuator:', error);
            statusDiv.textContent = `❌ Network error: ${error.message}`;
            statusDiv.style.color = '#ff6b6b';
        } finally {
            // Re-enable button after a short delay
            setTimeout(() => {
                button.disabled = false;
            }, 1000);
        }
    }

    refreshAdminStatus() {
        // Update WebSocket status
        const wsStatus = document.getElementById('admin-ws-status');
        if (this.socket && this.socket.connected) {
            wsStatus.textContent = 'Connected';
            wsStatus.style.color = '#2ed573';
        } else {
            wsStatus.textContent = 'Disconnected';
            wsStatus.style.color = '#ff6b6b';
        }

        // Update session server status
        const sessionStatus = document.getElementById('admin-session-status');
        if (this.sessionServerRunning) {
            sessionStatus.textContent = 'Running';
            sessionStatus.style.color = '#2ed573';
        } else {
            sessionStatus.textContent = 'Stopped';
            sessionStatus.style.color = '#ff6b6b';
        }

        // Update current page
        const currentPage = document.querySelector('.page.active');
        const pageId = currentPage ? currentPage.id.replace('page-', '') : '-';
        document.getElementById('admin-current-page').textContent = pageId;

        // Update user data
        document.getElementById('admin-user-name').textContent = AppState.name || '-';
        document.getElementById('admin-user-age').textContent = AppState.age || '-';
        document.getElementById('admin-user-height').textContent = AppState.height || '-';

        // Update calibration data
        const calibAngle = this.currentAngle !== null ? `${this.currentAngle.toFixed(2)}°` : '-';
        document.getElementById('admin-calibration-angle').textContent = calibAngle;

        const calibStatus = AppState.calibration.isCalibrated ? 'Calibrated' :
            this.calibrationActive ? 'In Progress' : 'Not Started';
        document.getElementById('admin-calibration-status').textContent = calibStatus;

        const statusColor = AppState.calibration.isCalibrated ? '#2ed573' :
            this.calibrationActive ? '#ffa502' : '#ff6b6b';
        document.getElementById('admin-calibration-status').style.color = statusColor;
    }

    // =========================================================================
    // CALIBRATION
    // =========================================================================

    startCalibration() {
        console.log('Starting calibration...');
        this.calibrationActive = true;
        this.calibrationReady = false;
        this.currentAngle = null;

        // Clear any existing auto-confirm timer
        if (this.calibrationAutoConfirmTimer) {
            clearTimeout(this.calibrationAutoConfirmTimer);
            this.calibrationAutoConfirmTimer = null;
        }

        // Reset UI
        this.updateSensorDisplay(1, null);
        this.updateSensorDisplay(2, null);
        this.updateAngleDisplay(null);
        this.updateCalibrationMessage('wachten', 'Wachten op sensorgegevens...');

        // Disable confirm button
        const confirmBtn = document.getElementById('btn-calibration-confirm');
        if (confirmBtn) {
            confirmBtn.disabled = true;
            confirmBtn.classList.remove('ready');
        }

        // Notify server that calibration started
        if (this.socket && this.socket.connected) {
            this.socket.emit('calibration_started');
        }
    }

    handleToFData(data) {
        // data: { sensor1: number|null, sensor2: number|null, angle: number|null, simulation: boolean }
        const { sensor1, sensor2, angle, simulation } = data;

        // Update state
        AppState.calibration.sensor1 = sensor1;
        AppState.calibration.sensor2 = sensor2;
        this.currentAngle = angle;

        // Update sensor displays
        this.updateSensorDisplay(1, sensor1);
        this.updateSensorDisplay(2, sensor2);

        // Update angle display
        this.updateAngleDisplay(angle);

        // Update simulation indicator
        this.updateSimulationIndicator(simulation);

        // Check if position is valid
        this.checkCalibrationReady(angle);
    }

    updateSensorDisplay(sensorNum, distance) {
        const valueDisplayEl = document.getElementById(`sensor${sensorNum}-value-display`);

        if (!valueDisplayEl) return;

        if (distance === null || distance === undefined) {
            valueDisplayEl.textContent = '-- cm';
            valueDisplayEl.style.color = 'rgba(255, 255, 255, 0.4)';
        } else {
            // Display distance in cm
            valueDisplayEl.textContent = (distance * 100).toFixed(1) + ' cm';
            valueDisplayEl.style.color = '#2ed573';
        }
    }

    updateAngleDisplay(angle) {
        const angleValueEl = document.getElementById('angle-value');
        const sliderIndicator = document.getElementById('slider-indicator');
        const sliderInstruction = document.getElementById('slider-instruction');
        const systemGroup = document.getElementById('system-group');

        if (!angleValueEl) return;

        if (angle === null || angle === undefined) {
            angleValueEl.textContent = '--';
            if (sliderInstruction) sliderInstruction.textContent = 'Wachten op sensorgegevens...';
            if (sliderIndicator) sliderIndicator.style.left = '50%';
            if (systemGroup) systemGroup.setAttribute('transform', 'translate(200, 200) rotate(0)');
            return;
        }

        // Display angle
        angleValueEl.textContent = angle.toFixed(1);

        const { angleTolerance, angleOkTolerance } = this.calibrationConfig;
        const absAngle = Math.abs(angle);

        // Update instruction text
        if (sliderInstruction) {
            if (absAngle <= angleTolerance) {
                sliderInstruction.textContent = '✓ Perfect!';
                sliderInstruction.style.color = '#2ed573';
            } else if (absAngle <= angleOkTolerance) {
                sliderInstruction.textContent = 'Bijna klaar, nog even bijsturen...';
                sliderInstruction.style.color = '#ffa502';
            } else if (angle > 0) {
                sliderInstruction.textContent = '← Draai de robot naar LINKS (met de klok mee)';
                sliderInstruction.style.color = '#ff6b6b';
            } else {
                sliderInstruction.textContent = 'Draai de robot naar RECHTS (tegen de klok in) →';
                sliderInstruction.style.color = '#ff6b6b';
            }
        }

        // Update slider indicator position
        // Map angle from -10 to +10 degrees to 0% to 100% of slider
        if (sliderIndicator) {
            const clampedAngle = Math.max(-10, Math.min(10, angle));
            const percentage = ((clampedAngle + 10) / 20) * 100;
            sliderIndicator.style.left = `${percentage}%`;
        }

        // Update SVG system rotation
        if (systemGroup) {
            // Negate the angle to mirror it correctly (system tilts opposite to sensor reading)
            systemGroup.setAttribute('transform', `translate(200, 200) rotate(${-angle})`);
        }

        // Update sensor line positions based on angle
        this.updateSensorLines(angle);
    }

    updateSensorLines(angle) {
        const sensor1Line = document.getElementById('sensor1-line');
        const sensor2Line = document.getElementById('sensor2-line');

        if (!sensor1Line || !sensor2Line) return;

        // Calculate sensor positions after rotation
        // Center is at (200, 200), sensors at (-40, 50) and (40, 50) relative to center (bottom edge facing wall)
        const centerX = 200;
        const centerY = 200;
        // Negate angle to mirror it correctly
        const angleRad = (-angle * Math.PI) / 180;

        // Sensor 1 (left)
        const s1LocalX = -40;
        const s1LocalY = 50;
        const s1X = centerX + s1LocalX * Math.cos(angleRad) - s1LocalY * Math.sin(angleRad);
        const s1Y = centerY + s1LocalX * Math.sin(angleRad) + s1LocalY * Math.cos(angleRad);

        // Sensor 2 (right)
        const s2LocalX = 40;
        const s2LocalY = 50;
        const s2X = centerX + s2LocalX * Math.cos(angleRad) - s2LocalY * Math.sin(angleRad);
        const s2Y = centerY + s2LocalX * Math.sin(angleRad) + s2LocalY * Math.cos(angleRad);

        // Update line positions (keep y2 at wall level - now at bottom y=430)
        sensor1Line.setAttribute('x1', s1X);
        sensor1Line.setAttribute('y1', s1Y);
        sensor1Line.setAttribute('x2', s1X);
        sensor1Line.setAttribute('y2', 430);

        sensor2Line.setAttribute('x1', s2X);
        sensor2Line.setAttribute('y1', s2Y);
        sensor2Line.setAttribute('x2', s2X);
        sensor2Line.setAttribute('y2', 430);

        // Update line colors based on sensor readings
        if (AppState.calibration.sensor1 !== null && AppState.calibration.sensor1 !== undefined) {
            sensor1Line.setAttribute('stroke', 'rgba(46, 213, 115, 0.6)');
            sensor1Line.setAttribute('stroke-width', '3');
        } else {
            sensor1Line.setAttribute('stroke', 'rgba(102, 126, 234, 0.4)');
            sensor1Line.setAttribute('stroke-width', '2');
        }

        if (AppState.calibration.sensor2 !== null && AppState.calibration.sensor2 !== undefined) {
            sensor2Line.setAttribute('stroke', 'rgba(46, 213, 115, 0.6)');
            sensor2Line.setAttribute('stroke-width', '3');
        } else {
            sensor2Line.setAttribute('stroke', 'rgba(102, 126, 234, 0.4)');
            sensor2Line.setAttribute('stroke-width', '2');
        }
    }

    updateSimulationIndicator(isSimulation) {
        const simIndicator = document.getElementById('simulation-indicator');
        if (simIndicator) {
            if (isSimulation) {
                simIndicator.textContent = 'SIMULATION MODE';
                simIndicator.classList.remove('hidden');
            } else {
                simIndicator.classList.add('hidden');
            }
        }
    }

    checkCalibrationReady(angle) {
        const confirmBtn = document.getElementById('btn-calibration-confirm');
        if (!confirmBtn) return;

        const { angleTolerance, angleOkTolerance, autoConfirmDelay } = this.calibrationConfig;

        // Check if we have a valid angle reading
        if (angle === null || angle === undefined) {
            this.calibrationReady = false;
            this.updateCalibrationMessage('wachten', 'Wachten op sensorgegevens...');
            confirmBtn.disabled = true;
            confirmBtn.classList.remove('ready');
            // Clear auto-confirm timer
            if (this.calibrationAutoConfirmTimer) {
                clearTimeout(this.calibrationAutoConfirmTimer);
                this.calibrationAutoConfirmTimer = null;
            }
            return;
        }

        const absAngle = Math.abs(angle);

        if (absAngle <= angleTolerance) {
            // Perfect angle - enable button and start auto-confirm timer
            this.calibrationReady = true;

            // Start auto-confirm countdown if not already started
            if (!this.calibrationAutoConfirmTimer) {
                const countdown = Math.ceil(autoConfirmDelay / 1000);
                this.updateCalibrationMessage('success', `Perfect angle (${angle.toFixed(1)}°)! Auto-confirming in ${countdown}s...`);

                this.calibrationAutoConfirmTimer = setTimeout(() => {
                    console.log('Auto-confirming calibration after perfect alignment');
                    this.confirmCalibration();
                }, autoConfirmDelay);
            }

            confirmBtn.disabled = false;
            confirmBtn.classList.add('ready');
        } else if (absAngle <= angleOkTolerance) {
            // Acceptable angle - enable button but don't auto-confirm
            this.calibrationReady = true;
            this.updateCalibrationMessage('success', `Good angle (${angle.toFixed(1)}°). You can confirm or adjust further.`);
            confirmBtn.disabled = false;
            confirmBtn.classList.add('ready');
            // Clear auto-confirm timer if angle is not perfect
            if (this.calibrationAutoConfirmTimer) {
                clearTimeout(this.calibrationAutoConfirmTimer);
                this.calibrationAutoConfirmTimer = null;
            }
        } else {
            // Angle needs adjustment
            this.calibrationReady = false;
            const direction = angle > 0 ? 'links' : 'rechts';
            this.updateCalibrationMessage('warning', `Hoek is ${angle.toFixed(1)}°. Draai de robot naar ${direction}.`);
            confirmBtn.disabled = true;
            confirmBtn.classList.remove('ready');
            // Clear auto-confirm timer
            if (this.calibrationAutoConfirmTimer) {
                clearTimeout(this.calibrationAutoConfirmTimer);
                this.calibrationAutoConfirmTimer = null;
            }
        }
    }

    updateCalibrationMessage(type, message) {
        const messageEl = document.getElementById('calibration-message');
        const textEl = document.getElementById('calibration-status-text');

        if (!messageEl || !textEl) return;

        textEl.textContent = message;
        messageEl.className = `calibration-message ${type}`;
    }

    confirmCalibration() {
        if (!this.calibrationReady) return;

        console.log('Calibration confirmed');
        this.calibrationActive = false;

        // Clear auto-confirm timer to prevent double-triggering
        if (this.calibrationAutoConfirmTimer) {
            clearTimeout(this.calibrationAutoConfirmTimer);
            this.calibrationAutoConfirmTimer = null;
        }

        AppState.calibration.isCalibrated = true;
        AppState.calibration.angle = this.currentAngle;

        // Notify server
        if (this.socket && this.socket.connected) {
            this.socket.emit('calibration_confirmed', {
                sensor1: AppState.calibration.sensor1,
                sensor2: AppState.calibration.sensor2,
                angle: this.currentAngle
            });
        }

        // Proceed to next page (video1)
        this.showPage('video1');
        this.playVideo('video1');
    }

    // =========================================================================
    // HEIGHT ADJUSTMENT
    // =========================================================================

    startHeightAdjustment() {
        console.log('Starting height adjustment...');

        // Hide instructions, title, status message, and button - show countdown
        const instructions = document.getElementById('height-instructions');
        const title = document.querySelector('.height-adjustment-title');
        const goButton = document.getElementById('btn-height-go');
        const statusMessage = document.getElementById('height-status-message');
        const countdownDisplay = document.getElementById('countdown-display');

        instructions.classList.add('hidden');
        if (title) title.classList.add('hidden');
        goButton.disabled = true;
        goButton.classList.add('hidden');
        statusMessage.classList.add('hidden');

        // Show countdown display
        countdownDisplay.classList.remove('hidden');

        // Start 10-second countdown
        this.startCountdown(10, () => {
            // When countdown finishes, hide countdown and show measuring display
            countdownDisplay.classList.add('hidden');
            const measuringDisplay = document.getElementById('measuring-display');
            measuringDisplay.classList.remove('hidden');

            // Then trigger height measurement
            this.triggerHeightMeasurement();
        });
    }

    startCountdown(seconds, callback) {
        console.log(`Starting ${seconds} second countdown...`);

        let remainingSeconds = seconds;
        const countdownNumber = document.getElementById('countdown-number');
        const countdownRing = document.getElementById('countdown-ring-progress');

        // Set initial display
        countdownNumber.textContent = remainingSeconds;

        // Animate the ring
        const updateRing = () => {
            const circumference = 2 * Math.PI * 85; // 85 is the radius from the SVG
            const offset = circumference * (1 - (seconds - remainingSeconds) / seconds);
            countdownRing.style.strokeDashoffset = offset;
        };
        updateRing();

        const interval = setInterval(() => {
            remainingSeconds--;
            countdownNumber.textContent = remainingSeconds;
            updateRing();

            if (remainingSeconds <= 0) {
                clearInterval(interval);
                if (callback) callback();
            }
        }, 1000);
    }

    triggerHeightMeasurement() {
        console.log('Triggering height measurement...');

        // Notify Python to start measurement
        // Measuring display is already visible
        if (this.socket && this.socket.connected) {
            this.socket.emit('start_height_measurement', { timestamp: Date.now() });
        }
    }

    handleHeightMeasurementComplete(data) {
        console.log('Handling height measurement complete:', data);

        if (data.success) {
            // Keep measuring display visible - just continue showing the stick figure
            // The backend will automatically trigger actuator movement
        } else {
            // Measurement failed - reset to initial state
            const measuringDisplay = document.getElementById('measuring-display');
            const goButton = document.getElementById('btn-height-go');
            const instructions = document.getElementById('height-instructions');
            const title = document.querySelector('.height-adjustment-title');
            const statusMessage = document.getElementById('height-status-message');
            const statusText = document.getElementById('height-status-text');

            measuringDisplay.classList.add('hidden');
            goButton.disabled = false;
            goButton.classList.remove('hidden');
            instructions.classList.remove('hidden');
            if (title) title.classList.remove('hidden');
            statusMessage.classList.remove('hidden');
            statusText.textContent = 'Meting mislukt. Probeer het opnieuw.';
        }
    }

    handleActuatorMovementComplete(data) {
        console.log('Handling actuator movement complete:', data);

        // If this is a reset movement, just clear the flag and return to start page
        if (this.isResetting) {
            console.log('Reset movement complete, returning to start page');
            this.isResetting = false;
            this.showPage('start');
            return;
        }

        // Otherwise, handle normal height adjustment completion
        // Keep the stick figure visible for a brief moment, then proceed to next page
        setTimeout(() => {
            this.showPage('video2');
            this.playVideo('video2');
        }, 1000);
    }

    // =========================================================================
    // GAME MANAGEMENT
    // =========================================================================

    startGame(character) {
        console.log('Starting game:', character);
        this.activeGame = character;

        // Notify Python that game is starting
        if (this.socket && this.socket.connected) {
            this.socket.emit('game_started', { character: character });
        }

        // Initialize step UI for penguin and parrot
        if (character === 'penguin' || character === 'parrot') {
            this.currentStep = 1;
            this.updateStepIndicator(character, 1);
            this.updateStickFigure(character, 1);
        }

        // Initialize Spine animation for this character
        this.initSpineForCharacter(character);
    }

    stopGame() {
        if (this.activeGame) {
            console.log('Stopping game:', this.activeGame);

            // Clear monkey game timer if active
            if (this.monkeyGameTimer) {
                clearTimeout(this.monkeyGameTimer);
                this.monkeyGameTimer = null;
            }

            // Notify Python
            if (this.socket && this.socket.connected) {
                this.socket.emit('game_stopped', { character: this.activeGame });
            }

            this.activeGame = null;
        }

        // Reset sound manager
        this.soundManager.reset();
    }

    startMonkeyGameTimer() {
        // Clear any existing timer
        if (this.monkeyGameTimer) {
            clearTimeout(this.monkeyGameTimer);
        }

        console.log(`Starting monkey game timer (${this.monkeyGameDuration / 1000} seconds)...`);

        this.monkeyGameTimer = setTimeout(() => {
            console.log('Monkey game timer complete - stopping game to advance...');
            this.monkeyGameTimer = null;
            this.stopGame();
        }, this.monkeyGameDuration);
    }

    handleAdvancePage(data) {
        console.log('Advancing:', data);

        // If we're waiting for measurement, don't advance yet - measurement_complete will handle it
        if (this.waitingForMeasurement) {
            console.log('Skipping advance_page - waiting for measurement to complete');
            return;
        }

        // Handle the new data structure from server
        const from = data.from;
        const to = data.to;

        // Map to the correct next page
        // Note: 'parrot' means advance TO parrot game (via video3 first)
        // 'receipt' means advance to results (via video5 first)
        const pageMap = {
            'parrot': 'video3',
            'receipt': 'video5'
        };

        const nextPage = pageMap[to];

        if (nextPage) {
            if (nextPage.startsWith('video')) {
                this.showPage(nextPage);
                this.playVideo(nextPage);
            } else {
                this.showPage(nextPage);
            }
        } else {
            console.warn('Unknown target page:', to);
        }
    }

    // =========================================================================
    // SPINE ANIMATION INTEGRATION
    // =========================================================================

    initSpineForCharacter(character) {
        const canvas = document.getElementById(`spineCanvas-${character}`);
        if (!canvas) {
            console.error('Canvas not found for character:', character);
            return;
        }

        // Create a new game system for this character
        if (!this.gameSystems[character]) {
            this.gameSystems[character] = new GameAnimationSystem(character, canvas);
        } else {
            // Reinitialize if needed
            this.gameSystems[character].reinit();
        }
    }

    handlePoseData(data) {
        // Only process if we have an active game
        if (!this.activeGame) return;

        const gameSystem = this.gameSystems[this.activeGame];
        if (gameSystem) {
            gameSystem.handlePoseData(data);
        }

        // Update posture display and check for perfect pose
        // Handle both old format (posture) and new compact format (p)
        const posture = data.p || data.posture;
        if (posture) {
            this.updatePostureDisplay(this.activeGame, posture);
            this.checkPerfectPosture(posture);
        }
    }

    isPosturePerfect(posture) {
        // Check if all required body parts are in "perfect" state
        const requiredParts = ['left_arm', 'right_arm', 'shoulders', 'neck', 'hips', 'left_leg', 'right_leg'];

        for (const part of requiredParts) {
            if (!posture[part] || posture[part] !== 'perfect') {
                return false;
            }
        }

        return true;
    }

    checkPerfectPosture(posture) {
        // Don't trigger if already triggered or no active game
        if (this.measurementTriggered || !this.activeGame) {
            return;
        }

        // Update current step from posture data if available
        if (posture.current_step) {
            this.currentStep = posture.current_step;
        }

        // Update step indicator
        this.updateStepIndicator(this.activeGame, this.currentStep);

        if (this.isPosturePerfect(posture)) {
            this.perfectPostureCount++;

            // Show feedback to user
            const feedbackEl = document.getElementById(`posture-feedback-${this.activeGame}`);
            if (feedbackEl) {
                const percentage = Math.min(100, (this.perfectPostureCount / this.perfectPostureThreshold) * 100);
                feedbackEl.textContent = `Perfect! Houd vast... (${Math.round(percentage)}%)`;
                feedbackEl.style.color = '#00ff00';
                feedbackEl.style.fontWeight = 'bold';
            }

            console.log(`Perfect posture step ${this.currentStep}: ${this.perfectPostureCount}/${this.perfectPostureThreshold}`);

            // When threshold is reached, either advance step or trigger measurement
            if (this.perfectPostureCount >= this.perfectPostureThreshold) {
                if (this.currentStep < this.maxSteps) {
                    // Advance to next step
                    this.advanceToNextStep();
                } else {
                    // Final step - trigger measurement
                    this.triggerMeasurementFromPerfectPose();
                }
            }
        } else {
            // Reset counter if posture is not perfect
            if (this.perfectPostureCount > 0) {
                console.log('Posture no longer perfect. Resetting counter.');
                const feedbackEl = document.getElementById(`posture-feedback-${this.activeGame}`);
                if (feedbackEl) {
                    feedbackEl.textContent = 'Blijf poseren...';
                    feedbackEl.style.color = '#ffaa00';
                    feedbackEl.style.fontWeight = 'normal';
                }
            }
            this.perfectPostureCount = 0;
        }
    }

    advanceToNextStep() {
        console.log(`⏩ Advancing from step ${this.currentStep} to step ${this.currentStep + 1}`);
        this.perfectPostureCount = 0;  // Reset counter for next step

        // Show step completed popup for 1 second
        this.showStepCompletedPopup(this.currentStep);

        // Tell server to advance step
        if (this.socket && this.socket.connected) {
            this.socket.emit('advance_step', {
                character: this.activeGame,
                current_step: this.currentStep
            });
        }

        // Increment local step counter (server will confirm via step_changed event)
        this.currentStep++;
        this.updateStepIndicator(this.activeGame, this.currentStep);
        this.updateStickFigure(this.activeGame, this.currentStep);
    }

    showStepCompletedPopup(completedStep) {
        const popup = document.getElementById('popup-step-completed');
        const textEl = document.getElementById('step-completed-text');

        if (popup && textEl) {
            textEl.textContent = `Stap ${completedStep} voltooid!`;
            popup.classList.remove('hidden');

            // Hide popup after 2 seconds
            setTimeout(() => {
                popup.classList.add('hidden');
            }, 2000);
        }
    }

    updateStepIndicator(character, step) {
        // Update step indicator UI
        const indicatorEl = document.getElementById(`step-indicator-${character}`);
        if (indicatorEl) {
            indicatorEl.textContent = `Stap ${step} van ${this.maxSteps}`;

            // Update step dots
            for (let i = 1; i <= this.maxSteps; i++) {
                const dotEl = document.getElementById(`step-dot-${character}-${i}`);
                if (dotEl) {
                    dotEl.classList.remove('active', 'completed');
                    if (i < step) {
                        dotEl.classList.add('completed');
                    } else if (i === step) {
                        dotEl.classList.add('active');
                    }
                }
            }
        }

        // Update the instruction text based on character and step
        this.updateStepInstruction(character, step);
    }

    updateStepInstruction(character, step) {
        const instructionEl = document.querySelector(`#page-${character} .game-instruction strong`);
        if (!instructionEl) return;

        const instructions = {
            penguin: {
                1: 'Strek je linkerarm horizontaal uit (90°) - rechterarm mag vrij hangen',
                2: 'Strek je rechterarm horizontaal uit (90°) - linkerarm mag vrij hangen',
                3: 'Laat beide armen langs je lichaam hangen'
            },
            parrot: {
                1: 'Strek beide armen schuin omhoog (45° boven horizontaal)',
                2: 'Laat beide armen schuin naar beneden hangen (45° onder horizontaal)',
                3: 'Strek beide armen horizontaal zijwaarts uit'
            }
        };

        if (instructions[character] && instructions[character][step]) {
            instructionEl.textContent = instructions[character][step];
        }
    }

    updateStickFigure(character, step) {
        // Update the stick figure SVG based on character and step
        if (character === 'penguin') {
            const leftArm = document.getElementById('penguin-left-arm');
            const rightArm = document.getElementById('penguin-right-arm');

            if (!leftArm || !rightArm) return;

            // Reset opacity for active arms
            leftArm.setAttribute('stroke', '#fff');
            rightArm.setAttribute('stroke', '#fff');

            if (step === 1) {
                // Left arm horizontal, right arm down (neutral)
                leftArm.setAttribute('x2', '20');
                leftArm.setAttribute('y2', '38');

                rightArm.setAttribute('x2', '57');
                rightArm.setAttribute('y2', '58');
                rightArm.setAttribute('stroke', 'rgba(255,255,255,0.4)');

            } else if (step === 2) {
                // Right arm horizontal, left arm down (neutral)
                leftArm.setAttribute('x2', '42');
                leftArm.setAttribute('y2', '58');
                leftArm.setAttribute('stroke', 'rgba(255,255,255,0.4)');

                rightArm.setAttribute('x2', '80');
                rightArm.setAttribute('y2', '38');

            } else if (step === 3) {
                // Both arms down
                leftArm.setAttribute('x2', '42');
                leftArm.setAttribute('y2', '58');

                rightArm.setAttribute('x2', '57');
                rightArm.setAttribute('y2', '58');
            }
        } else if (character === 'parrot') {
            const leftArm = document.getElementById('parrot-left-arm');
            const rightArm = document.getElementById('parrot-right-arm');

            if (!leftArm || !rightArm) return;

            if (step === 1) {
                // Both arms 45° up
                leftArm.setAttribute('x2', '20');
                leftArm.setAttribute('y2', '18');
                rightArm.setAttribute('x2', '80');
                rightArm.setAttribute('y2', '18');
            } else if (step === 2) {
                // Both arms 45° down
                leftArm.setAttribute('x2', '20');
                leftArm.setAttribute('y2', '58');
                rightArm.setAttribute('x2', '80');
                rightArm.setAttribute('y2', '58');
            } else if (step === 3) {
                // Both arms horizontal
                leftArm.setAttribute('x2', '20');
                leftArm.setAttribute('y2', '38');
                rightArm.setAttribute('x2', '80');
                rightArm.setAttribute('y2', '38');
            }
        }
    }

    async triggerMeasurementFromPerfectPose() {
        console.log('\n🎉 PERFECT POSTURE ACHIEVED! Triggering measurement...');
        this.measurementTriggered = true;
        this.perfectPostureCount = 0;

        // Update feedback
        const feedbackEl = document.getElementById(`posture-feedback-${this.activeGame}`);
        if (feedbackEl) {
            feedbackEl.textContent = '✓ Perfect! Taking measurement...';
            feedbackEl.style.color = '#00ff00';
        }

        // For monkey game, just stop the game (backend will advance to receipt)
        if (this.activeGame === 'monkey') {
            console.log('Monkey game complete - stopping game to advance to receipt...');
            if (feedbackEl) {
                feedbackEl.textContent = '✓ Perfect! Great job!';
            }
            // Short delay before stopping to show feedback
            setTimeout(() => {
                this.stopGame();
            }, 1000);
            return;
        }

        // Trigger the measurement (for penguin and parrot)
        try {
            await this.triggerMeasurement('auto');

            // For penguin and parrot, show loading screen and wait for measurement
            if (this.activeGame === 'penguin' || this.activeGame === 'parrot') {
                this.waitingForMeasurement = true;
                this.currentMeasurementGame = this.activeGame;
                this.showLoadingScreen(`Verwerking van ${this.activeGame === 'penguin' ? 'lengte' : 'spanwijdte'} meting...`);
            }
        } catch (error) {
            console.error('Failed to trigger measurement:', error);
            this.measurementTriggered = false;  // Allow retry
            if (feedbackEl) {
                feedbackEl.textContent = 'Meting mislukt. Probeer het opnieuw.';
                feedbackEl.style.color = '#ff0000';
            }
        }
    }

    // =========================================================================
    // POSTURE DISPLAY
    // =========================================================================

    initPostureGrids() {
        const postureItems = `
            <div class="posture-item">
                <span class="posture-label">Linker arm</span>
                <span class="posture-value status-unknown" data-posture="leftArm">onbekend</span>
            </div>
            <div class="posture-item">
                <span class="posture-label">Rechter Arm</span>
                <span class="posture-value status-unknown" data-posture="rightArm">onbekend</span>
            </div>
            <div class="posture-item">
                <span class="posture-label">Schouders</span>
                <span class="posture-value status-unknown" data-posture="shoulders">onbekend</span>
            </div>
            <div class="posture-item">
                <span class="posture-label">Nek</span>
                <span class="posture-value status-unknown" data-posture="neck">onbekend</span>
            </div>
            <div class="posture-item">
                <span class="posture-label">Heupen</span>
                <span class="posture-value status-unknown" data-posture="hips">onbekend</span>
            </div>
            <div class="posture-item">
                <span class="posture-label">Linker Been</span>
                <span class="posture-value status-unknown" data-posture="leftLeg">onbekend</span>
            </div>
            <div class="posture-item">
                <span class="posture-label">Rechter Been</span>
                <span class="posture-value status-unknown" data-posture="rightLeg">onbekend</span>
            </div>
        `;

        ['penguin', 'parrot', 'monkey'].forEach(character => {
            const grid = document.getElementById(`posture-grid-${character}`);
            if (grid) {
                grid.innerHTML = postureItems;
            }
        });
    }

    updatePostureDisplay(character, posture) {
        const grid = document.getElementById(`posture-grid-${character}`);
        if (!grid) return;

        const postureMap = {
            'left_arm': 'leftArm',
            'right_arm': 'rightArm',
            'shoulders': 'shoulders',
            'neck': 'neck',
            'hips': 'hips',
            'left_leg': 'leftLeg',
            'right_leg': 'rightLeg'
        };

        for (const [key, dataAttr] of Object.entries(postureMap)) {
            const value = posture[key] || 'unknown';
            const element = grid.querySelector(`[data-posture="${dataAttr}"]`);
            if (element) {
                element.textContent = value;
                element.className = 'posture-value ' + this.getStatusClass(value);
            }
        }
    }

    getStatusClass(status) {
        if (status === 'perfect') return 'status-perfect';
        if (status === 'unknown') return 'status-unknown';
        return 'status-warning';
    }

    // =========================================================================
    // RESULTS DISPLAY
    // =========================================================================

    async displayResults() {
        console.log('=== FETCHING RESULTS FROM BACKEND ===');

        try {
            // Fetch measurements from backend AND trigger receipt printing
            const response = await fetch('/api/receipt');
            const data = await response.json();

            console.log('Backend response:', data);

            if (!data.success) {
                console.error('Failed to fetch measurements from backend');
                return;
            }

            // Log print status
            if (data.printed) {
                console.log('✅ Receipt printed successfully');
            } else {
                console.log('⚠️ Receipt printing failed');
            }

            // Extract actual data from response
            const userData = data.data;

            // Display user info
            document.getElementById('results-name-display').textContent = userData.name || '-';
            document.getElementById('results-age-display').textContent = userData.age || '-';

            console.log('User data:', { name: userData.name, age: userData.age });
            console.log('All measurements:', userData.measurements);

            // Display height measurement (penguin)
            const penguinEl = document.getElementById('results-penguin');
            const penguinData = userData.measurements?.penguin;
            console.log('Penguin data:', penguinData);

            if (penguinEl) {
                if (penguinData && penguinData.height_cm) {
                    penguinEl.innerHTML = `<p class="measurement-value">${penguinData.height_cm.toFixed(1)} cm</p>`;
                    console.log('✅ Displayed penguin height:', penguinData.height_cm);
                } else {
                    penguinEl.textContent = 'Geen data';
                    console.log('⚠️  No penguin data available');
                }
            }

            // Display armspan measurement (parrot)
            const parrotEl = document.getElementById('results-parrot');
            const parrotData = userData.measurements?.parrot;
            console.log('Parrot data:', parrotData);

            if (parrotEl) {
                if (parrotData && parrotData.armspan_cm) {
                    parrotEl.innerHTML = `<p class="measurement-value">${parrotData.armspan_cm.toFixed(1)} cm</p>`;
                    console.log('✅ Displayed parrot armspan:', parrotData.armspan_cm);
                } else {
                    parrotEl.textContent = 'Geen data';
                    console.log('⚠️  No parrot data available');
                }
            }

        } catch (error) {
            console.error('Error fetching measurements:', error);
            // Fallback to local data if backend fetch fails
            this.displayResultsFromLocalState();
        }
    }

    displayResultsFromLocalState() {
        console.log('Falling back to local state');
        const userData = AppState.getUserData();
        const measurements = AppState.getMeasurements();

        document.getElementById('results-name-display').textContent = userData.name || '-';
        document.getElementById('results-age-display').textContent = userData.age || '-';

        const penguinEl = document.getElementById('results-penguin');
        const penguinData = measurements['penguin'];
        if (penguinEl) {
            if (penguinData && penguinData.height_cm) {
                penguinEl.innerHTML = `<p class="measurement-value">${penguinData.height_cm.toFixed(1)} cm</p>`;
            } else {
                penguinEl.textContent = 'Geen data';
            }
        }

        const parrotEl = document.getElementById('results-parrot');
        const parrotData = measurements['parrot'];
        if (parrotEl) {
            if (parrotData && parrotData.armspan_cm) {
                parrotEl.innerHTML = `<p class="measurement-value">${parrotData.armspan_cm.toFixed(1)} cm</p>`;
            } else {
                parrotEl.textContent = 'Geen data';
            }
        }
    }

    // =========================================================================
    // RESET FUNCTIONALITY
    // =========================================================================

    resetAdventure() {
        console.log('=== RESETTING ADVENTURE ===');

        // Clear all timers
        if (this.measurementCountdown) {
            clearInterval(this.measurementCountdown);
        }

        // Stop any active game
        this.stopGame();

        // Reset state (this also notifies Python and clears all data including calibration)
        // Reset session server flag
        this.sessionServerRunning = false;

        // Reset state (this also notifies Python)
        AppState.resetAdventure();

        // Hide loading screen and reset measurement state
        this.hideLoadingScreen();
        this.waitingForMeasurement = false;
        this.currentMeasurementGame = null;

        // Set flag to indicate this is a reset movement (not height adjustment)
        this.isResetting = true;

        // Move camera down when restarting
        console.log('Adventure restarting - moving camera down');
        this.socket.emit('move_camera_down');

        // Reset local controller calibration state
        this.calibrationActive = false;
        this.calibrationReady = false;
        this.currentAngle = null;
        console.log('Controller calibration state reset');

        // Hide all popups
        document.querySelectorAll('.popup-overlay').forEach(popup => {
            popup.classList.add('hidden');
        });

        // Reset all videos
        ['video1', 'video2', 'video3', 'video4', 'video5'].forEach(videoId => {
            const video = document.getElementById(videoId);
            if (video) {
                video.pause();
                video.currentTime = 0;
            }
        });

        // Reset calibration UI
        this.updateSensorDisplay(1, null);
        this.updateSensorDisplay(2, null);
        this.updateAngleDisplay(null);
        this.updateCalibrationMessage('wachten', 'Wachten op sensorgegevens...');

        // Ensure calibration confirm button is disabled
        const confirmBtn = document.getElementById('btn-calibration-confirm');
        if (confirmBtn) {
            confirmBtn.disabled = true;
            confirmBtn.classList.remove('ready');
        }

        // Reset height adjustment UI
        const heightInstructions = document.getElementById('height-instructions');
        const countdownDisplay = document.getElementById('countdown-display');
        const measuringDisplay = document.getElementById('measuring-display');
        const calculatingDisplay = document.getElementById('calculating-display');
        const actuatorDisplay = document.getElementById('actuator-display');
        const heightStatusMessage = document.getElementById('height-status-message');
        const heightGoButton = document.getElementById('btn-height-go');

        if (heightInstructions) heightInstructions.classList.remove('hidden');
        if (countdownDisplay) countdownDisplay.classList.add('hidden');
        if (measuringDisplay) measuringDisplay.classList.add('hidden');
        if (calculatingDisplay) calculatingDisplay.classList.add('hidden');
        if (actuatorDisplay) actuatorDisplay.classList.add('hidden');
        if (heightStatusMessage) heightStatusMessage.classList.remove('hidden');
        if (heightGoButton) {
            heightGoButton.disabled = false;
            heightGoButton.classList.remove('hidden');
        }

        // Go to start page
        this.showPage('start');

        console.log('Adventure reset complete');
    }
}

// =========================================================================
// GAME ANIMATION SYSTEM (Per-Character Spine Animation)
// =========================================================================

class GameAnimationSystem {
    constructor(character, canvas) {
        this.character = character;
        this.canvas = canvas;
        this.config = CharacterConfigs[character];

        // Spine properties
        this.gl = null;
        this.skeleton = null;
        this.animationState = null;
        this.skeletonRenderer = null;
        this.mvp = null;
        this.shader = null;
        this.batcher = null;
        this.assetManager = null;
        this.lastFrameTime = Date.now() / 1000;
        this.spineReady = false;

        // Pose data - use typed arrays for performance
        this.currentKeypoints = null;  // Will be Float32Array
        this.previousKeypoints = null;
        // Smoothing: 0 = no smoothing (instant), 0.5 = balanced
        // Set to 0 for lowest latency, increase for smoother but laggier animation
        this.smoothingFactor = 0.15;  // Very responsive

        // Bone cache for O(1) lookup instead of O(n) findBone
        this.boneCache = {};

        // Pre-allocated keypoint object to avoid GC
        this.keypointBuffer = new Array(17).fill(null).map(() => ({ x: 0, y: 0, confidence: 0 }));

        // Animation loop
        this.animationId = null;

        this.init();
    }

    init() {
        console.log(`Initializing GameAnimationSystem for ${this.character}`);
        this.waitForSpineRuntime();
    }

    reinit() {
        if (this.spineReady) {
            this.startAnimation();
        } else {
            this.waitForSpineRuntime();
        }
    }

    waitForSpineRuntime() {
        const spineObj = (typeof spine !== 'undefined' && spine) ||
            (typeof window !== 'undefined' && window.spine);

        if (spineObj && spineObj.Matrix4 && spineObj.Shader && spineObj.PolygonBatcher) {
            if (typeof spine === 'undefined') {
                window.spine = spineObj;
            }
            this.initSpine();
            return;
        }

        setTimeout(() => this.waitForSpineRuntime(), 100);
    }

    async initSpine() {
        try {
            this.gl = this.canvas.getContext('webgl', {
                alpha: false,
                preserveDrawingBuffer: false
            });

            if (!this.gl) {
                console.error('WebGL not supported');
                return;
            }

            this.mvp = new spine.Matrix4();
            this.shader = spine.Shader.newTwoColoredTextured(this.gl);
            this.batcher = new spine.PolygonBatcher(this.gl);
            this.skeletonRenderer = new spine.SkeletonRenderer(this.gl);

            this.loadCharacter();
        } catch (error) {
            console.error('Failed to initialize Spine:', error);
        }
    }

    loadCharacter() {
        const config = this.config;
        console.log(`Loading character: ${config.name}`);

        this.assetManager = new spine.AssetManager(this.gl, '/static/' + config.basePath);
        this.assetManager.loadText(config.files.json);
        this.assetManager.loadTextureAtlas(config.files.atlas);

        this.waitForAssets();
    }

    waitForAssets() {
        if (this.assetManager.isLoadingComplete()) {
            if (this.assetManager.getErrors().length > 0) {
                console.error('Asset loading errors:', this.assetManager.getErrors());
                return;
            }
            this.createSkeleton();
        } else {
            requestAnimationFrame(() => this.waitForAssets());
        }
    }

    createSkeleton() {
        try {
            const config = this.config;

            const atlas = this.assetManager.get(config.files.atlas);
            const atlasLoader = new spine.AtlasAttachmentLoader(atlas);
            const skeletonJson = new spine.SkeletonJson(atlasLoader);
            skeletonJson.scale = config.scale;

            const skeletonData = skeletonJson.readSkeletonData(
                this.assetManager.get(config.files.json)
            );

            this.skeleton = new spine.Skeleton(skeletonData);
            this.skeleton.setToSetupPose();

            this.disableAllConstraints();

            // Cache bone references for fast lookup
            this.cacheBones();

            this.skeleton.x = this.canvas.width / 2 + config.positionOffset.x;
            this.skeleton.y = this.canvas.height / 2 + config.positionOffset.y;

            const stateData = new spine.AnimationStateData(skeletonData);
            this.animationState = new spine.AnimationState(stateData);

            const animations = skeletonData.animations;
            if (animations.length > 0) {
                this.animationState.setAnimation(0, animations[0].name, true);
            }

            this.spineReady = true;
            console.log(`Character "${config.name}" loaded successfully`);

            this.startAnimation();
        } catch (error) {
            console.error('Failed to create skeleton:', error);
        }
    }

    disableAllConstraints() {
        if (!this.skeleton) return;

        this.skeleton.ikConstraints.forEach(ik => { ik.mix = 0; });
        this.skeleton.transformConstraints.forEach(tc => {
            tc.mixRotate = 0;
            tc.mixX = 0;
            tc.mixY = 0;
            tc.mixScaleX = 0;
            tc.mixScaleY = 0;
            tc.mixShearY = 0;
        });
        this.skeleton.pathConstraints.forEach(pc => {
            pc.mixRotate = 0;
            pc.mixX = 0;
            pc.mixY = 0;
        });
    }

    // Cache bone references for O(1) lookup
    cacheBones() {
        if (!this.skeleton) return;
        this.boneCache = {};
        // Cache all controlled bones
        if (this.config.controlledBones) {
            this.config.controlledBones.forEach(boneName => {
                const bone = this.skeleton.findBone(boneName);
                if (bone) this.boneCache[boneName] = bone;
            });
        }
        // Cache bones from calculations
        if (this.config.boneCalculations) {
            Object.keys(this.config.boneCalculations).forEach(boneName => {
                if (!this.boneCache[boneName]) {
                    const bone = this.skeleton.findBone(boneName);
                    if (bone) this.boneCache[boneName] = bone;
                }
            });
        }
    }

    handlePoseData(data) {
        // Handle both old format (keypoints) and new compact format (k)
        const rawKeypoints = data.k || data.keypoints;
        if (!rawKeypoints || rawKeypoints.length === 0) {
            this.currentKeypoints = null;
            return;
        }

        // Convert compact array format [[x,y,c],...] to object format in-place
        // Reuse pre-allocated buffer to avoid GC pressure
        const isCompact = Array.isArray(rawKeypoints[0]);

        for (let i = 0; i < rawKeypoints.length && i < 17; i++) {
            const kp = rawKeypoints[i];
            const buf = this.keypointBuffer[i];
            if (isCompact) {
                buf.x = kp[0];
                buf.y = kp[1];
                buf.confidence = kp[2];
            } else {
                buf.x = kp.x;
                buf.y = kp.y;
                buf.confidence = kp.confidence;
            }
        }

        // Apply smoothing in-place
        if (this.currentKeypoints && this.smoothingFactor > 0) {
            const sf = this.smoothingFactor;
            const invSf = 1 - sf;
            for (let i = 0; i < 17; i++) {
                const buf = this.keypointBuffer[i];
                const prev = this.currentKeypoints[i];
                if (prev) {
                    // Adaptive: reduce smoothing for fast movements
                    const dx = buf.x - prev.x;
                    const dy = buf.y - prev.y;
                    const vel = dx * dx + dy * dy;  // Skip sqrt for speed
                    const factor = vel > 0.001 ? sf * 0.4 : sf;  // Less smoothing when fast
                    const invF = 1 - factor;
                    buf.x = prev.x * factor + buf.x * invF;
                    buf.y = prev.y * factor + buf.y * invF;
                }
            }
        }

        // Swap buffers (previous becomes current reference)
        this.currentKeypoints = this.keypointBuffer;
    }

    // YOLO keypoint indices
    static KEYPOINTS = {
        nose: 0, leftEye: 1, rightEye: 2, leftEar: 3, rightEar: 4,
        leftShoulder: 5, rightShoulder: 6, leftElbow: 7, rightElbow: 8,
        leftWrist: 9, rightWrist: 10, leftHip: 11, rightHip: 12,
        leftKnee: 13, rightKnee: 14, leftAnkle: 15, rightAnkle: 16
    };

    getKeypoint(name, minConfidence = 0.3) {
        if (!this.currentKeypoints) return null;
        const index = GameAnimationSystem.KEYPOINTS[name];
        if (index === undefined) return null;
        const point = this.currentKeypoints[index];
        return (point && point.confidence > minConfidence) ? point : null;
    }

    calculateAngle(x1, y1, x2, y2) {
        const dx = x2 - x1;
        const dy = y2 - y1;
        return Math.atan2(-dy, dx) * (180 / Math.PI);
    }

    clampAngle(angle, boneName) {
        const limits = this.config.boneLimits[boneName];
        if (!limits) return angle;
        if (limits.min === null && limits.max === null) return angle;

        const min = limits.min;
        const max = limits.max;

        if (min !== null && max !== null && min > max) {
            if (angle >= min || angle <= max) return angle;
            const distToMin = Math.abs(angle - min);
            const distToMax = Math.abs(angle - max);
            return distToMin < distToMax ? min : max;
        }

        if (min !== null && angle < min) return min;
        if (max !== null && angle > max) return max;
        return angle;
    }

    applyBoneRotation(boneName, angle) {
        // Use cached bone for O(1) lookup
        const bone = this.boneCache[boneName] || this.skeleton.findBone(boneName);
        if (!bone) return null;

        const offset = this.config.boneOffsets[boneName] || 0;
        const finalAngle = this.clampAngle(angle + offset, boneName);
        bone.rotation = finalAngle;
        return bone;
    }

    applyPoseToSkeleton() {
        // Reset controlled bones using cache
        const controlledBones = this.config.controlledBones;
        for (let i = 0; i < controlledBones.length; i++) {
            const boneName = controlledBones[i];
            const bone = this.boneCache[boneName];
            if (bone) {
                bone.rotation = bone.data.rotation;
            }
        }

        // Build keypoints object - inline for speed
        const kp = this.currentKeypoints;
        if (!kp) return;

        const minConf = 0.3;
        const minConfLow = 0.2;

        // Direct index access instead of getKeypoint calls
        const keypoints = {
            nose: kp[0]?.confidence > minConfLow ? kp[0] : null,
            leftEye: kp[1]?.confidence > minConf ? kp[1] : null,
            rightEye: kp[2]?.confidence > minConf ? kp[2] : null,
            leftShoulder: kp[5]?.confidence > minConf ? kp[5] : null,
            rightShoulder: kp[6]?.confidence > minConf ? kp[6] : null,
            leftElbow: kp[7]?.confidence > minConf ? kp[7] : null,
            rightElbow: kp[8]?.confidence > minConf ? kp[8] : null,
            leftWrist: kp[9]?.confidence > minConf ? kp[9] : null,
            rightWrist: kp[10]?.confidence > minConf ? kp[10] : null,
            leftHip: kp[11]?.confidence > minConf ? kp[11] : null,
            rightHip: kp[12]?.confidence > minConf ? kp[12] : null,
            leftKnee: kp[13]?.confidence > minConf ? kp[13] : null,
            rightKnee: kp[14]?.confidence > minConf ? kp[14] : null,
            leftAnkle: kp[15]?.confidence > minConf ? kp[15] : null,
            rightAnkle: kp[16]?.confidence > minConf ? kp[16] : null
        };

        let hipCenter = null;
        let shoulderCenter = null;

        if (keypoints.leftHip && keypoints.rightHip) {
            hipCenter = {
                x: (keypoints.leftHip.x + keypoints.rightHip.x) * 0.5,
                y: (keypoints.leftHip.y + keypoints.rightHip.y) * 0.5
            };
        }
        if (keypoints.leftShoulder && keypoints.rightShoulder) {
            shoulderCenter = {
                x: (keypoints.leftShoulder.x + keypoints.rightShoulder.x) * 0.5,
                y: (keypoints.leftShoulder.y + keypoints.rightShoulder.y) * 0.5
            };
        }

        const helpers = {
            angle: this.calculateAngle.bind(this),
            hipCenter,
            shoulderCenter
        };

        const calculations = this.config.boneCalculations;
        if (!calculations) return;

        for (const [boneName, calculateFn] of Object.entries(calculations)) {
            if (typeof calculateFn !== 'function') continue;

            const angle = calculateFn(keypoints, helpers);
            if (angle !== null && angle !== undefined) {
                this.applyBoneRotation(boneName, angle);
            }
        }
    }

    drawSpineCharacter() {
        if (!this.gl) return;

        this.gl.clearColor(0.1, 0.1, 0.15, 1);
        this.gl.clear(this.gl.COLOR_BUFFER_BIT);

        if (!this.spineReady || !this.skeleton) return;

        const now = Date.now() / 1000;
        const delta = now - this.lastFrameTime;
        this.lastFrameTime = now;

        let avgConfidence = 0;
        const kp = this.currentKeypoints;
        if (kp && kp.length > 0) {
            let totalConf = 0;
            for (let i = 0; i < kp.length; i++) {
                totalConf += kp[i].confidence;
            }
            avgConfidence = totalConf / kp.length;
        }

        const config = this.config;

        if (kp && kp.length > 0 && avgConfidence >= 0.40) {
            this.skeleton.x = this.canvas.width / 2 + config.positionOffset.x;
            this.skeleton.y = this.canvas.height / 2 + config.positionOffset.y;

            this.animationState.clearTracks();
            this.disableAllConstraints();
            this.applyPoseToSkeleton();
        } else {
            this.skeleton.x = this.canvas.width / 2 + config.positionOffset.x;
            this.skeleton.y = this.canvas.height / 2 + config.positionOffset.y;

            if (this.animationState.tracks.length === 0) {
                this.skeleton.setToSetupPose();
                const animations = this.skeleton.data.animations;
                if (animations.length > 0) {
                    this.animationState.setAnimation(0, animations[0].name, true);
                }
            }
            this.animationState.update(delta);
            this.animationState.apply(this.skeleton);
        }

        this.skeleton.updateWorldTransform(spine.Physics.none);

        this.mvp.ortho2d(0, 0, this.canvas.width, this.canvas.height);

        this.shader.bind();
        this.shader.setUniformi(spine.Shader.SAMPLER, 0);
        this.shader.setUniform4x4f(spine.Shader.MVP_MATRIX, this.mvp.values);

        this.batcher.begin(this.shader);
        this.skeletonRenderer.draw(this.batcher, this.skeleton);
        this.batcher.end();

        this.shader.unbind();
    }

    startAnimation() {
        if (this.animationId) {
            cancelAnimationFrame(this.animationId);
        }

        // Use native requestAnimationFrame rate (typically 60Hz) for smoothest animation
        // No frame throttling for lowest latency
        const animate = (currentTime) => {
            this.animationId = requestAnimationFrame(animate);
            this.drawSpineCharacter();
        };

        this.animationId = requestAnimationFrame(animate);
    }

    stop() {
        if (this.animationId) {
            cancelAnimationFrame(this.animationId);
            this.animationId = null;
        }
    }
}

// =========================================================================
// INITIALIZE APPLICATION
// =========================================================================

document.addEventListener('DOMContentLoaded', () => {
    console.log('Starting Movement Adventure...');
    window.appController = new AppController();
});