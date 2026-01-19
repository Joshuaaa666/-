# Model parameters
MODEL_NAME = 'ArcFace'
DETECTOR_BACKEND = 'mtcnn'
ENFORCE_DETECTION = False
FACE_DB = "representations_ArcFace.pkl"

# Face recognition threshold
DIFF_THRESHOLD = 0.55  # 0.40
DIST_THRESHOLD = 3.0
FACE_THRESHOLD = 0.95

# TODO(elliexyang): Should use camera params from robot config yaml
# Camera parameters
FX = 660.692  # 387
FY = 660.692  # 387
CX = 645.539  # 318
CY = 358.112  # 250
