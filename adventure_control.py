"""
Adventure Control Module - Simplified Version
Control the Movement Adventure from your Python code.

This version works with the simplified adventure_server.py that:
- Only has penguin (height) and parrot (armspan) games
- Auto-advances after measurement
- Stores measurements in session

QUICK START:
    from adventure_control import trigger_measurement, get_measurements, reset_adventure
    
    # Trigger a measurement (camera captures, then processes)
    trigger_measurement()  # Current game determines what to measure
    
    # Get stored measurements
    data = get_measurements()
    print(f"Height: {data['height_cm']}cm")
    print(f"Armspan: {data['armspan_cm']}cm")
    
    # Reset the adventure
    reset_adventure()

MAIN FUNCTIONS:
    trigger_measurement() - Capture and measure for current game
    get_measurements() - Get all stored measurements
    get_receipt() - Get complete receipt data
    reset_adventure() - Reset to start screen
    get_status() - Get current session status
    is_connected() - Check if server is running

GAME FLOW:
    1. User starts session → penguin game
    2. trigger_measurement() → measures height → auto-advance to parrot
    3. trigger_measurement() → measures armspan → auto-advance to receipt
    4. Receipt shows both measurements
"""

import requests
import json
import time

# Server configuration
SERVER_URL = 'http://localhost:5000'


# =============================================================================
# MAIN CONTROL FUNCTIONS
# =============================================================================

def trigger_measurement():
    """
    Trigger a measurement for the current game.
    
    The measurement type is determined by the current game:
    - penguin → height measurement
    - parrot → armspan measurement
    
    After measurement completes, the system automatically:
    1. Stores the measurement
    2. Restarts the camera
    3. Advances to the next game (or receipt)

    Returns:
        dict: {
            'success': bool,
            'game': str,
            'height_cm': float,
            'armspan_cm': float
        }
        None if error
        
    Example:
        # When on penguin game
        result = trigger_measurement()
        # → Measures height, advances to parrot
        
        # When on parrot game  
        result = trigger_measurement()
        # → Measures armspan, advances to receipt
    """
    url = f'{SERVER_URL}/api/measurement/trigger'

    try:
        response = requests.post(url)
        response.raise_for_status()
        data = response.json()
        
        if data.get('success'):
            game = data.get('game', 'unknown')
            height = data.get('height_cm', 0)
            armspan = data.get('armspan_cm', 0)
            print(f"[Adventure] Measurement complete for {game}")
            print(f"            Height: {height:.1f}cm, Armspan: {armspan:.1f}cm")
        
        return data

    except requests.exceptions.ConnectionError:
        print(f"[Adventure] ERROR: Cannot connect to server at {SERVER_URL}")
        print("[Adventure] Make sure adventure_server.py is running!")
        return None
    except Exception as e:
        print(f"[Adventure] ERROR: {e}")
        return None


def get_measurements():
    """
    Get all stored measurements from the session.

    Returns:
        dict: {
            'height_cm': float or None,
            'armspan_cm': float or None,
            'measurements': {
                'penguin': {'height_cm': float, 'timestamp': float} or None,
                'parrot': {'armspan_cm': float, 'timestamp': float} or None
            }
        }
        None if error
        
    Example:
        data = get_measurements()
        if data:
            if data['height_cm']:
                print(f"Height: {data['height_cm']:.1f}cm")
            if data['armspan_cm']:
                print(f"Armspan: {data['armspan_cm']:.1f}cm")
    """
    url = f'{SERVER_URL}/api/status'

    try:
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()
        
        return {
            'height_cm': data.get('height_cm'),
            'armspan_cm': data.get('armspan_cm'),
            'measurements': data.get('measurements', {})
        }

    except requests.exceptions.ConnectionError:
        print(f"[Adventure] ERROR: Cannot connect to server at {SERVER_URL}")
        return None
    except Exception as e:
        print(f"[Adventure] ERROR: {e}")
        return None


def get_receipt():
    """
    Get complete receipt data including user info and measurements.

    Returns:
        dict: {
            'success': bool,
            'data': {
                'name': str,
                'age': int,
                'height_cm': float,
                'armspan_cm': float,
                'measurements': dict
            }
        }
        None if error
        
    Example:
        receipt = get_receipt()
        if receipt and receipt.get('success'):
            data = receipt['data']
            print(f"Name: {data['name']}")
            print(f"Age: {data['age']}")
            print(f"Height: {data['height_cm']:.1f}cm")
            print(f"Armspan: {data['armspan_cm']:.1f}cm")
    """
    url = f'{SERVER_URL}/api/receipt'

    try:
        response = requests.get(url)
        response.raise_for_status()
        return response.json()

    except requests.exceptions.ConnectionError:
        print(f"[Adventure] ERROR: Cannot connect to server at {SERVER_URL}")
        return None
    except Exception as e:
        print(f"[Adventure] ERROR: {e}")
        return None


def reset_adventure():
    """
    Reset the adventure to the start screen.
    - Clears all user data and measurements
    - Stops camera server
    - Returns to start screen

    Returns:
        dict: {'success': bool, 'message': str}
        None if error
        
    Example:
        reset_adventure()
        print("Adventure reset to start")
    """
    url = f'{SERVER_URL}/api/reset'

    try:
        response = requests.post(url)
        response.raise_for_status()
        print("[Adventure] Reset to start screen")
        return response.json()

    except requests.exceptions.ConnectionError:
        print(f"[Adventure] ERROR: Cannot connect to server at {SERVER_URL}")
        return None
    except Exception as e:
        print(f"[Adventure] ERROR: {e}")
        return None


# =============================================================================
# STATUS & INFO FUNCTIONS
# =============================================================================

def get_status():
    """
    Get current session status.

    Returns:
        dict: {
            'user_name': str or None,
            'user_age': int or None,
            'current_game': str or None,  # 'penguin', 'parrot', or None
            'height_cm': float or None,
            'armspan_cm': float or None,
            'measurements': {
                'penguin': dict or None,
                'parrot': dict or None
            }
        }
        None if error
        
    Example:
        status = get_status()
        if status:
            print(f"User: {status['user_name']}, Age: {status['user_age']}")
            print(f"Current game: {status['current_game']}")
            if status['height_cm']:
                print(f"Height: {status['height_cm']:.1f}cm")
    """
    url = f'{SERVER_URL}/api/status'

    try:
        response = requests.get(url)
        response.raise_for_status()
        return response.json()

    except requests.exceptions.ConnectionError:
        print(f"[Adventure] ERROR: Cannot connect to server at {SERVER_URL}")
        return None
    except Exception as e:
        print(f"[Adventure] ERROR: {e}")
        return None


def get_user_info():
    """
    Get the current user's name and age.

    Returns:
        tuple: (name: str, age: int) or (None, None) if not set
        
    Example:
        name, age = get_user_info()
        if name:
            print(f"User: {name}, Age: {age}")
    """
    status = get_status()
    if status:
        return status.get('user_name'), status.get('user_age')
    return None, None


def get_current_game():
    """
    Get the currently active game.

    Returns:
        str: 'penguin', 'parrot', or None
        
    Example:
        game = get_current_game()
        if game == 'penguin':
            print("Height measurement game active")
        elif game == 'parrot':
            print("Armspan measurement game active")
        else:
            print("No game active")
    """
    status = get_status()
    if status:
        return status.get('current_game')
    return None


def is_connected():
    """
    Check if the server is running and reachable.

    Returns:
        bool: True if server is reachable, False otherwise
        
    Example:
        if is_connected():
            print("Server is running!")
        else:
            print("Server is not running. Start with: python adventure_server.py")
    """
    try:
        response = requests.get(f'{SERVER_URL}/api/status', timeout=2)
        return response.status_code == 200
    except:
        return False


# =============================================================================
# ADVANCED FUNCTIONS (for debugging/testing)
# =============================================================================

def manual_advance(from_game, to_game):
    """
    Manually advance from one game to another.
    (Normally this happens automatically after measurement)

    Args:
        from_game: 'penguin' or 'parrot'
        to_game: 'parrot' or 'receipt'

    Returns:
        dict: Response from server
        None if error
        
    Example:
        # Skip penguin measurement and go to parrot
        manual_advance('penguin', 'parrot')
        
    Note:
        This is mainly for testing. Normal flow is:
        trigger_measurement() → auto-advance
    """
    if from_game not in ['penguin', 'parrot']:
        raise ValueError(f"Invalid from_game: {from_game}. Must be 'penguin' or 'parrot'")
    
    url = f'{SERVER_URL}/api/advance/{from_game}'

    try:
        response = requests.post(url)
        response.raise_for_status()
        print(f"[Adventure] Advanced from {from_game} to {to_game}")
        return response.json()

    except requests.exceptions.ConnectionError:
        print(f"[Adventure] ERROR: Cannot connect to server at {SERVER_URL}")
        return None
    except Exception as e:
        print(f"[Adventure] ERROR: {e}")
        return None


def start_session():
    """
    Start the camera server session.
    (Normally done automatically when user clicks start)

    Returns:
        dict: {'success': bool, 'message': str, 'pid': int}
        None if error
        
    Example:
        result = start_session()
        if result and result['success']:
            print(f"Camera server started (PID: {result['pid']})")
    """
    url = f'{SERVER_URL}/api/start_session'

    try:
        response = requests.post(url)
        response.raise_for_status()
        print("[Adventure] Camera server started")
        return response.json()

    except requests.exceptions.ConnectionError:
        print(f"[Adventure] ERROR: Cannot connect to server at {SERVER_URL}")
        return None
    except Exception as e:
        print(f"[Adventure] ERROR: {e}")
        return None


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def wait_for_game(game_name, timeout=30):
    """
    Wait until a specific game becomes active.

    Args:
        game_name: 'penguin' or 'parrot'
        timeout: Maximum seconds to wait (default: 30)

    Returns:
        bool: True if game became active, False if timeout
        
    Example:
        if wait_for_game('penguin'):
            print("Penguin game is now active!")
            trigger_measurement()
    """
    start_time = time.time()
    
    while time.time() - start_time < timeout:
        current_game = get_current_game()
        if current_game == game_name:
            return True
        time.sleep(0.5)
    
    return False


def wait_for_measurement(game_name, timeout=60):
    """
    Wait until a measurement for a specific game is complete.

    Args:
        game_name: 'penguin' or 'parrot'
        timeout: Maximum seconds to wait (default: 60)

    Returns:
        dict: Measurement data if complete, None if timeout
        
    Example:
        # Trigger measurement and wait for result
        trigger_measurement()
        result = wait_for_measurement('penguin')
        if result:
            print(f"Height measured: {result['height_cm']:.1f}cm")
    """
    start_time = time.time()
    
    while time.time() - start_time < timeout:
        measurements = get_measurements()
        if measurements and measurements.get('measurements', {}).get(game_name):
            return measurements['measurements'][game_name]
        time.sleep(0.5)
    
    return None


def print_status():
    """
    Print a formatted status report.
    
    Example:
        print_status()
        # Output:
        # === Adventure Status ===
        # User: John (Age 25)
        # Current Game: penguin
        # Height: 175.0cm
        # Armspan: Not measured
    """
    status = get_status()
    
    if not status:
        print("❌ Cannot get status (server not connected)")
        return
    
    print("\n" + "=" * 40)
    print("ADVENTURE STATUS")
    print("=" * 40)
    
    # User info
    if status.get('user_name'):
        print(f"User: {status['user_name']} (Age {status['user_age']})")
    else:
        print("User: Not set")
    
    # Current game
    game = status.get('current_game')
    if game:
        print(f"Current Game: {game}")
    else:
        print("Current Game: None")
    
    # Measurements
    print("\nMeasurements:")
    if status.get('height_cm'):
        print(f"  Height: {status['height_cm']:.1f}cm")
    else:
        print(f"  Height: Not measured")
    
    if status.get('armspan_cm'):
        print(f"  Armspan: {status['armspan_cm']:.1f}cm")
    else:
        print(f"  Armspan: Not measured")
    
    print("=" * 40 + "\n")


# =============================================================================
# INTERACTIVE TEST MODE
# =============================================================================

if __name__ == '__main__':
    print("=" * 60)
    print("ADVENTURE CONTROL - INTERACTIVE TEST")
    print("=" * 60)

    # Check connection
    if not is_connected():
        print("\n❌ ERROR: Server not running!")
        print("Start the server with: python adventure_server.py")
        exit(1)

    print("\n✅ Connected to server!")
    
    # Show current status
    print_status()
    
    print("\nCommands:")
    print("  1 - Trigger measurement (for current game)")
    print("  2 - Get measurements")
    print("  3 - Get status")
    print("  4 - Get receipt")
    print("  5 - Manual advance to parrot")
    print("  6 - Manual advance to receipt")
    print("  7 - Reset adventure")
    print("  8 - Print status")
    print("  0 - Exit")

    while True:
        try:
            choice = input("\nChoice: ").strip()

            if choice == '1':
                print("\n📸 Triggering measurement...")
                result = trigger_measurement()
                if result:
                    print(f"Result: {json.dumps(result, indent=2)}")

            elif choice == '2':
                print("\n📊 Getting measurements...")
                data = get_measurements()
                if data:
                    print(f"Height: {data.get('height_cm')}cm")
                    print(f"Armspan: {data.get('armspan_cm')}cm")
                    print(f"\nFull data: {json.dumps(data, indent=2)}")

            elif choice == '3':
                print("\n📋 Getting status...")
                status = get_status()
                if status:
                    print(json.dumps(status, indent=2))

            elif choice == '4':
                print("\n🧾 Getting receipt...")
                receipt = get_receipt()
                if receipt:
                    print(json.dumps(receipt, indent=2))

            elif choice == '5':
                print("\n➡️  Advancing penguin → parrot...")
                manual_advance('penguin', 'parrot')

            elif choice == '6':
                print("\n➡️  Advancing parrot → receipt...")
                manual_advance('parrot', 'receipt')

            elif choice == '7':
                print("\n🔄 Resetting adventure...")
                reset_adventure()

            elif choice == '8':
                print_status()

            elif choice == '0':
                print("\nGoodbye!")
                break

            else:
                print("Invalid choice")

        except KeyboardInterrupt:
            print("\n\nGoodbye!")
            break
        except Exception as e:
            print(f"Error: {e}")