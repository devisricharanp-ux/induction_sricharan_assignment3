import cv2
import numpy as np

def detect_aruco_tag(image):
    if image is None:
        return False, 0, None, 0.0

    # Convert to Grayscale
    if len(image.shape) == 3:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    else:
        gray = image.copy()

    # Dictionary specified for this project
    aruco_dict = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_1000)
    
    # Highly permissive parameters for simulation shaders/rendering
    parameters = cv2.aruco.DetectorParameters()
    parameters.adaptiveThreshWinSizeMin = 3
    parameters.adaptiveThreshWinSizeMax = 23
    parameters.adaptiveThreshWinSizeStep = 4
    parameters.minMarkerPerimeterRate = 0.01  # Detect smaller/distant tags
    parameters.polygonalApproxAccuracyRate = 0.05

    # Prepare versions to test: original gray and color-inverted gray
    # (In case the sim tag rendering has inverted black/white borders)
    images_to_check = [gray, cv2.bitwise_not(gray)]

    for img in images_to_check:
        if hasattr(cv2.aruco, 'ArucoDetector'):
            detector = cv2.aruco.ArucoDetector(aruco_dict, parameters)
            corners, ids, _ = detector.detectMarkers(img)
        else:
            corners, ids, _ = cv2.aruco.detectMarkers(img, aruco_dict, parameters=parameters)

        if ids is not None and len(ids) > 0:
            pts = corners[0][0]
            # Center X coordinate in pixels
            cx = int((pts[0][0] + pts[2][0]) / 2.0)
            
            # Width of the detected marker in pixels
            width_px = np.linalg.norm(pts[0] - pts[1])
            
            # Distance estimation formula
            focal_length = 500.0  
            real_marker_size = 0.15 
            current_dist = (real_marker_size * focal_length) / (width_px + 1e-5)

            return True, cx, ids[0][0], current_dist

    return False, 0, None, 0.0