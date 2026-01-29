/**
 * Application State Management
 * All data is stored in memory only - nothing is persisted to disk/localStorage
 */

const AppState = {
    // User data (only in memory)
    userData: {
        name: '',
        age: null
    },

    // Measurement results from Python (only in memory)
    measurements: {
        penguin: null,
        parrot: null,
        monkey: null
    },

    // Current page tracking
    currentPage: 'start',

    // Page flow order
    pageFlow: [
        'start',              // 0 - Start screen with background + start button
        'calibration',        // 1 - Position calibration with ToF sensors
        'video1',             // 2 - Introduction video
        'userInfo',           // 3 - Name and age input
        'height-adjustment',  // 4 - Height measurement and screen adjustment
        'video2',             // 5 - Video before penguin
        'penguin',            // 6 - Penguin game
        'video3',             // 7 - Video before parrot
        'parrot',             // 8 - Parrot game
        'video4',             // 9 - Video before monkey
        'monkey',             // 10 - Monkey game
        'video5',             // 11 - Final video
        'results'             // 12 - Results screen
    ],

    // Calibration data
    calibration: {
        sensor1: null,
        sensor2: null,
        angle: null,
        isCalibrated: false
    },

    // Height adjustment data
    heightAdjustment: {
        height: null,
        threshold: null,
        isAdjusted: false
    },

    // Timer for auto-reset on results page
    autoResetTimer: null,
    autoResetDuration: 5 * 60 * 1000, // 5 minutes in milliseconds

    // WebSocket reference
    socket: null,

    /**
     * Set user data
     */
    setUserData(name, age) {
        this.userData.name = name;
        this.userData.age = parseInt(age, 10);
        console.log('User data set:', this.userData);
    },

    /**
     * Get user data
     */
    getUserData() {
        return { ...this.userData };
    },

    /**
     * Set measurement result for a character
     */
    setMeasurement(character, data) {
        if (this.measurements.hasOwnProperty(character)) {
            this.measurements[character] = data;
            console.log(`Measurement set for ${character}:`, data);
        }
    },

    /**
     * Get all measurements
     */
    getMeasurements() {
        return { ...this.measurements };
    },

    /**
     * Get measurement for specific character
     */
    getMeasurement(character) {
        return this.measurements[character];
    },

    /**
     * Clear all data (for reset)
     */
    clearAllData() {
        console.log('Clearing all data...');
        this.userData = {
            name: '',
            age: null
        };
        this.measurements = {
            penguin: null,
            parrot: null,
            monkey: null
        };
        this.calibration = {
            sensor1: null,
            sensor2: null,
            angle: null,
            isCalibrated: false
        };
        this.heightAdjustment = {
            height: null,
            threshold: null,
            isAdjusted: false
        };
        console.log('All data cleared:', {
            userData: this.userData,
            measurements: this.measurements,
            calibration: this.calibration,
            heightAdjustment: this.heightAdjustment
        });

        // Notify Python about reset
        if (this.socket && this.socket.connected) {
            this.socket.emit('adventure_reset', { timestamp: Date.now() });
        }
    },

    /**
     * Get current page index
     */
    getCurrentPageIndex() {
        return this.pageFlow.indexOf(this.currentPage);
    },

    /**
     * Navigate to specific page
     */
    navigateTo(pageName) {
        if (this.pageFlow.includes(pageName)) {
            this.currentPage = pageName;
            return true;
        }
        return false;
    },

    /**
     * Go to next page in flow
     */
    nextPage() {
        const currentIndex = this.getCurrentPageIndex();
        if (currentIndex < this.pageFlow.length - 1) {
            this.currentPage = this.pageFlow[currentIndex + 1];
            return this.currentPage;
        }
        return null;
    },

    /**
     * Go to previous page in flow
     */
    previousPage() {
        const currentIndex = this.getCurrentPageIndex();
        if (currentIndex > 0) {
            this.currentPage = this.pageFlow[currentIndex - 1];
            return this.currentPage;
        }
        return null;
    },

    /**
     * Start auto-reset timer (for results page)
     */
    startAutoResetTimer(callback) {
        this.clearAutoResetTimer();
        this.autoResetTimer = setTimeout(() => {
            console.log('Auto-reset timer triggered');
            if (callback) callback();
        }, this.autoResetDuration);
        console.log('Auto-reset timer started (5 minutes)');
    },

    /**
     * Clear auto-reset timer
     */
    clearAutoResetTimer() {
        if (this.autoResetTimer) {
            clearTimeout(this.autoResetTimer);
            this.autoResetTimer = null;
            console.log('Auto-reset timer cleared');
        }
    },

    /**
     * Reset adventure to beginning
     */
    resetAdventure() {
        this.clearAllData();
        this.clearAutoResetTimer();
        this.currentPage = 'start';
    },

    /**
     * Validate age input (accepts any positive number)
     */
    validateAge(age) {
        const ageNum = parseInt(age, 10);
        return !isNaN(ageNum) && ageNum > 0;
    },

    /**
     * Validate name input
     */
    validateName(name) {
        return typeof name === 'string' && name.trim().length > 0;
    },

    /**
     * Set socket reference
     */
    setSocket(socket) {
        this.socket = socket;
    }
};

// Prevent modifications to the structure (but values can still change)
Object.seal(AppState.userData);
Object.seal(AppState.measurements);
