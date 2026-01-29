/**
 * Character Configuration File
 *
 * This file contains all the settings for each character.
 * Each character has different bones and may need different angle calculations.
 *
 * YOLO Keypoint indices (available in keypoints object):
 *   nose, leftEye, rightEye, leftEar, rightEar
 *   leftShoulder, rightShoulder, leftElbow, rightElbow
 *   leftWrist, rightWrist, leftHip, rightHip
 *   leftKnee, rightKnee, leftAnkle, rightAnkle
 *
 * Helper functions available in 'h' object:
 *   h.angle(x1, y1, x2, y2) - Calculate angle between two points (degrees)
 *   h.hipCenter            - { x, y } center point between hips (or null)
 *   h.shoulderCenter       - { x, y } center point between shoulders (or null)
 *
 * Each bone's calculate function should return:
 *   - A number (the rotation angle in degrees)
 *   - null to skip (bone keeps its setup pose rotation)
 */

const CharacterConfigs = {
    // =========================================================================
    // MONKEY
    // =========================================================================
    monkey: {
        name: 'Monkey',

        // File paths (relative to /static/)
        basePath: 'monkey/',
        files: {
            json: 'MonkeyV4.json',
            atlas: 'MonkeyV4.atlas'
        },

        // Skeleton scale and position
        scale: 1.0,
        positionOffset: { x: -540, y: 980 },

        // Bones to reset each frame before applying calculations
        controlledBones: [
            'body', 'head',
            'leg_upper_l', 'leg_lower_l', 'leg_upper_r', 'leg_lower_r',
            'arm_upper_r', 'arm_lower_r', 'arm_upper_l', 'arm_lower_l'
        ],

        // Rotation offsets added AFTER your calculation (in degrees)
        boneOffsets: {
            body: 180,
            head: 0,
            leg_upper_l: 0,
            leg_lower_l: 0,
            leg_upper_r: 0,
            leg_lower_r: 0,
            arm_upper_r: 90,
            arm_lower_r: 0,
            arm_upper_l: -90,
            arm_lower_l: 0
        },

        // Min/max rotation limits AFTER offset (null = no limit)
        boneLimits: {
            body: { min: 60, max: 120 },
            head: { min: -30, max: 30 },
            leg_upper_l: { min: null, max: null },
            leg_lower_l: { min: null, max: null },
            leg_upper_r: { min: null, max: null },
            leg_lower_r: { min: null, max: null },
            arm_upper_r: { min: null, max: null },
            arm_lower_r: { min: null, max: null },
            arm_upper_l: { min: null, max: null },
            arm_lower_l: { min: null, max: null }
        },

        // =================================================================
        // BONE CALCULATIONS
        // Each function receives: (keypoints, h)
        //   keypoints = { nose, leftShoulder, rightShoulder, ... }
        //   h = { angle, hipCenter, shoulderCenter }
        // Return: angle in degrees, or null to skip
        // =================================================================
        boneCalculations: {
            body: (kp, h) => {
                // Body/torso rotation based on hip-to-shoulder angle
                if (!h.hipCenter || !h.shoulderCenter) return null;
                if (!kp.leftHip || !kp.rightHip) return null;

                const torsoAngle = h.angle(
                    h.hipCenter.x, h.hipCenter.y,
                    h.shoulderCenter.x, h.shoulderCenter.y
                );
                const hipsAngle = h.angle(
                    kp.rightHip.x, kp.rightHip.y,
                    kp.leftHip.x, kp.leftHip.y
                );
                return -(torsoAngle - 0);
            },

            head: (kp, h) => {
                // Head rotation relative to body
                if (!kp.nose || !h.shoulderCenter) return null;

                const headAngle = h.angle(
                    -h.shoulderCenter.x, h.shoulderCenter.y,
                    -kp.nose.x, kp.nose.y
                );

                let bodyAngle = 90;
                if (h.hipCenter) {
                    bodyAngle = h.angle(
                        h.hipCenter.x, h.hipCenter.y,
                        h.shoulderCenter.x, h.shoulderCenter.y
                    );
                }
                return (headAngle - bodyAngle) * 0.5;
            },

            // Left upper leg (character's right = user's left side)
            leg_upper_l: (kp, h) => {
                if (!kp.leftHip || !kp.leftKnee) return null;
                return h.angle(-kp.leftHip.x, kp.leftHip.y, -kp.leftKnee.x, kp.leftKnee.y);
            },

            // Left lower leg
            leg_lower_l: (kp, h) => {
                if (!kp.leftHip || !kp.leftKnee || !kp.leftAnkle) return null;
                const thighAngle = h.angle(kp.leftHip.x, -kp.leftHip.y, kp.leftKnee.x, -kp.leftKnee.y);
                const shinAngle = h.angle(kp.leftKnee.x, -kp.leftKnee.y, kp.leftAnkle.x, -kp.leftAnkle.y);
                return shinAngle - thighAngle;
            },

            // Right upper leg (character's left = user's right side)
            leg_upper_r: (kp, h) => {
                if (!kp.rightHip || !kp.rightKnee) return null;
                return h.angle(-kp.rightHip.x, kp.rightHip.y, -kp.rightKnee.x, kp.rightKnee.y);
            },

            // Right lower leg
            leg_lower_r: (kp, h) => {
                if (!kp.rightHip || !kp.rightKnee || !kp.rightAnkle) return null;
                const thighAngle = h.angle(-kp.rightHip.x, -kp.rightHip.y, -kp.rightKnee.x, -kp.rightKnee.y);
                const shinAngle = h.angle(-kp.rightKnee.x, -kp.rightKnee.y, -kp.rightAnkle.x, -kp.rightAnkle.y);
                return -(shinAngle - thighAngle);
            },

            // Right upper arm
            arm_upper_r: (kp, h) => {
                if (!kp.rightShoulder || !kp.rightElbow) return null;
                return h.angle(kp.rightShoulder.x, -kp.rightShoulder.y, kp.rightElbow.x, -kp.rightElbow.y);
            },

            // Right lower arm
            arm_lower_r: (kp, h) => {
                if (!kp.rightShoulder || !kp.rightElbow || !kp.rightWrist) return null;
                const upperAngle = h.angle(kp.rightShoulder.x, -kp.rightShoulder.y, kp.rightElbow.x, -kp.rightElbow.y);
                const lowerAngle = h.angle(kp.rightElbow.x, -kp.rightElbow.y, kp.rightWrist.x, -kp.rightWrist.y);
                return lowerAngle - upperAngle;
            },

            // Left upper arm
            arm_upper_l: (kp, h) => {
                if (!kp.leftShoulder || !kp.leftElbow) return null;
                return h.angle(-kp.leftShoulder.x, kp.leftShoulder.y, -kp.leftElbow.x, kp.leftElbow.y);
            },

            // Left lower arm
            arm_lower_l: (kp, h) => {
                if (!kp.leftShoulder || !kp.leftElbow || !kp.leftWrist) return null;
                const upperAngle = h.angle(kp.leftShoulder.x, kp.leftShoulder.y, kp.leftElbow.x, kp.leftElbow.y);
                const lowerAngle = h.angle(kp.leftElbow.x, kp.leftElbow.y, kp.leftWrist.x, kp.leftWrist.y);
                return -(lowerAngle - upperAngle);
            }
        }
    },

    // =========================================================================
    // PENGUIN
    // =========================================================================
    penguin: {
        name: 'Penguin',

        basePath: 'penguin/',
        files: {
            json: 'PinguinV2.json',
            atlas: 'PinguinV2.atlas'
        },

        scale: 0.71,
        positionOffset: { x: -540, y: 980 },

        controlledBones: [
            'hips', 'body', 'head',
            'leg_l', 'leg_r',
            'arm_upper_r', 'arm_lower_r', 'arm_upper_l', 'arm_lower_l'
        ],

        boneOffsets: {
            hips: 0,
            body: 90,
            head: 0,
            leg_l: 0,
            leg_r: 0,
            arm_upper_r: 90,
            arm_lower_r: 0,
            arm_upper_l: -90,
            arm_lower_l: 0
        },

        boneLimits: {
            hips: { min: null, max: null },
            body: { min: -40, max: 40 },
            head: { min: -30, max: 30 },
            leg_l: { min: null, max: null },
            leg_r: { min: null, max: null },
            arm_upper_r: { min: null, max: null },
            arm_lower_r: { min: null, max: null },
            arm_upper_l: { min: null, max: null },
            arm_lower_l: { min: null, max: null }
        },

        boneCalculations: {
            hips: (kp, h) => {
                if (!kp.leftHip || !kp.rightHip) return null;
                return null //-h.angle(kp.rightHip.x, kp.rightHip.y, kp.leftHip.x, kp.leftHip.y);
            },

            body: (kp, h) => {
                // Body/torso rotation based on hip-to-shoulder angle
                if (!h.hipCenter || !h.shoulderCenter) return null;
                if (!kp.leftHip || !kp.rightHip) return null;

                const torsoAngle = h.angle(
                    h.hipCenter.x, h.hipCenter.y,
                    h.shoulderCenter.x, h.shoulderCenter.y
                );
                const hipsAngle = h.angle(
                    kp.rightHip.x, kp.rightHip.y,
                    kp.leftHip.x, kp.leftHip.y
                );
                return -(torsoAngle - 0);
            },

            head: (kp, h) => {
                // Head rotation relative to body
                if (!kp.nose || !h.shoulderCenter) return null;

                const headAngle = h.angle(
                    -h.shoulderCenter.x, h.shoulderCenter.y,
                    -kp.nose.x, kp.nose.y
                );

                let bodyAngle = 90;
                if (h.hipCenter) {
                    bodyAngle = h.angle(
                        h.hipCenter.x, h.hipCenter.y,
                        h.shoulderCenter.x, h.shoulderCenter.y
                    );
                }
                return (headAngle - bodyAngle) * 0.5;
            },

            // Penguin has simple legs (no knee joint)
            // leg_l: (kp, h) => {
            //     if (!kp.leftHip || !kp.leftAnkle) return null;
            //     return h.angle(-kp.leftHip.x, kp.leftHip.y, -kp.leftAnkle.x, kp.leftAnkle.y);
            // },

            // leg_r: (kp, h) => {
            //     if (!kp.rightHip || !kp.rightAnkle) return null;
            //     return h.angle(-kp.rightHip.x, kp.rightHip.y, -kp.rightAnkle.x, kp.rightAnkle.y);
            // },

            leg_l: (kp, h) => {
                if (!kp.leftHip || !kp.leftKnee) return null;
                return h.angle(-kp.leftHip.x, kp.leftHip.y, -kp.leftKnee.x, kp.leftKnee.y);
            },

            leg_r: (kp, h) => {
                if (!kp.rightHip || !kp.rightKnee) return null;
                return h.angle(-kp.rightHip.x, kp.rightHip.y, -kp.rightKnee.x, kp.rightKnee.y);
            },

            // Right upper arm
            arm_upper_r: (kp, h) => {
                if (!kp.rightShoulder || !kp.rightElbow) return null;
                return h.angle(kp.rightShoulder.x, -kp.rightShoulder.y, kp.rightElbow.x, -kp.rightElbow.y);
            },

            // Right lower arm
            arm_lower_r: (kp, h) => {
                if (!kp.rightShoulder || !kp.rightElbow || !kp.rightWrist) return null;
                const upperAngle = h.angle(kp.rightShoulder.x, -kp.rightShoulder.y, kp.rightElbow.x, -kp.rightElbow.y);
                const lowerAngle = h.angle(kp.rightElbow.x, -kp.rightElbow.y, kp.rightWrist.x, -kp.rightWrist.y);
                return lowerAngle - upperAngle;
            },

            // Left upper arm
            arm_upper_l: (kp, h) => {
                if (!kp.leftShoulder || !kp.leftElbow) return null;
                return h.angle(-kp.leftShoulder.x, kp.leftShoulder.y, -kp.leftElbow.x, kp.leftElbow.y);
            },

            // Left lower arm
            arm_lower_l: (kp, h) => {
                if (!kp.leftShoulder || !kp.leftElbow || !kp.leftWrist) return null;
                const upperAngle = h.angle(kp.leftShoulder.x, kp.leftShoulder.y, kp.leftElbow.x, kp.leftElbow.y);
                const lowerAngle = h.angle(kp.leftElbow.x, kp.leftElbow.y, kp.leftWrist.x, kp.leftWrist.y);
                return -(lowerAngle - upperAngle);
            }
        }
    },

    // =========================================================================
    // PARROT
    // =========================================================================
    parrot: {
        name: 'Parrot',

        basePath: 'parrot/',
        files: {
            json: 'ParrotV3.json',
            atlas: 'ParrotV3.atlas'
        },

        scale: 1.0,
        positionOffset: { x: -540, y: 980 },

        controlledBones: [
            'hips', 'body', 'head', 'tail',
            'arm_upper_r', 'arm_lower_r', 'arm_upper_l', 'arm_lower_l'
        ],

        boneOffsets: {
            hips: 0,
            body: 90,
            head: 0,
            tail: -90,
            arm_upper_r: 90, //90
            arm_lower_r: 0,
            arm_upper_l: -90,
            arm_lower_l: 0
        },

        boneLimits: {
            hips: { min: null, max: null },
            body: { min: -35, max: 35 },
            head: { min: -35, max: 35 },
            tail: { min: -101, max: -70 },
            arm_upper_r: { min: 220, max: -40 }, //min220
            arm_lower_r: { min: null, max: null },
            arm_upper_l: { min: 40, max: -220 },
            arm_lower_l: { min: null, max: null } //-80 80
        },

        boneCalculations: {
            hips: (kp, h) => {
                if (!kp.leftHip || !kp.rightHip) return null;
                return null //-h.angle(kp.rightHip.x, kp.rightHip.y, kp.leftHip.x, kp.leftHip.y);
            },

            body: (kp, h) => {
                // Body/torso rotation based on hip-to-shoulder angle
                if (!h.hipCenter || !h.shoulderCenter) return null;
                if (!kp.leftHip || !kp.rightHip) return null;

                const torsoAngle = h.angle(
                    h.hipCenter.x, h.hipCenter.y,
                    h.shoulderCenter.x, h.shoulderCenter.y
                );
                const hipsAngle = h.angle(
                    kp.rightHip.x, kp.rightHip.y,
                    kp.leftHip.x, kp.leftHip.y
                );
                return -(torsoAngle - 0);
            },

            head: (kp, h) => {
                // Head rotation relative to body
                if (!kp.nose || !h.shoulderCenter) return null;

                const headAngle = h.angle(
                    -h.shoulderCenter.x, h.shoulderCenter.y,
                    -kp.nose.x, kp.nose.y
                );

                let bodyAngle = 90;
                if (h.hipCenter) {
                    bodyAngle = h.angle(
                        h.hipCenter.x, h.hipCenter.y,
                        h.shoulderCenter.x, h.shoulderCenter.y
                    );
                }
                return (headAngle - bodyAngle) * 0.5;
            },

            tail: (_kp, h) => {
                // Tail moves opposite to body lean
                if (!h.hipCenter || !h.shoulderCenter) return null;
                const torsoAngle = h.angle(
                    h.hipCenter.x, h.hipCenter.y,
                    h.shoulderCenter.x, h.shoulderCenter.y
                );
                return -(torsoAngle - 90) * 0.7;
            },

            // Wings
            // Right upper arm
            arm_upper_r: (kp, h) => {
                if (!kp.rightShoulder || !kp.rightElbow) return null;
                return h.angle(kp.rightShoulder.x, -kp.rightShoulder.y, kp.rightElbow.x, -kp.rightElbow.y);
            },

            // Right lower arm
            arm_lower_r: (kp, h) => {
                if (!kp.rightShoulder || !kp.rightElbow || !kp.rightWrist) return null;
                const upperAngle = h.angle(kp.rightShoulder.x, -kp.rightShoulder.y, kp.rightElbow.x, -kp.rightElbow.y);
                const lowerAngle = h.angle(kp.rightElbow.x, -kp.rightElbow.y, kp.rightWrist.x, -kp.rightWrist.y);
                return lowerAngle - upperAngle;
            },

            // Left upper arm
            arm_upper_l: (kp, h) => {
                if (!kp.leftShoulder || !kp.leftElbow) return null;
                return h.angle(-kp.leftShoulder.x, kp.leftShoulder.y, -kp.leftElbow.x, kp.leftElbow.y);
            },

            // Left lower arm
            arm_lower_l: (kp, h) => {
                if (!kp.leftShoulder || !kp.leftElbow || !kp.leftWrist) return null;
                const upperAngle = h.angle(kp.leftShoulder.x, kp.leftShoulder.y, kp.leftElbow.x, kp.leftElbow.y);
                const lowerAngle = h.angle(kp.leftElbow.x, kp.leftElbow.y, kp.leftWrist.x, kp.leftWrist.y);
                return -(lowerAngle - upperAngle);
            }
        }
    }
};

// Helper to get list of available character names
const getAvailableCharacters = () => Object.keys(CharacterConfigs);
