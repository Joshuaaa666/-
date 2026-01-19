import contextlib
import os
import pickle
import time
from typing import List, Tuple
import cv2
import numpy as np
from deepface import DeepFace
from deepface.modules import modeling
from deepface.modules.detection import align_img_wrt_eyes, project_facial_area
from embodied_perception.sdk.face_detection import constants


class DeepfaceDetection:
    def __init__(self):
        cur_dir = os.path.dirname(os.path.abspath(__file__))
        rep_path = os.path.join(cur_dir, constants.FACE_DB)

        self.db_features, self.db_names = self._load_features(rep_path)
        self.face_detector = modeling.build_model(task='face_detector', model_name=constants.DETECTOR_BACKEND)

        with open(os.devnull, "w") as f, contextlib.redirect_stdout(f), contextlib.redirect_stderr(f):
            self.face_detector.detect_faces(np.ones((300, 300, 3), dtype=np.uint8))
            DeepFace.represent(img_path=np.ones((300, 300, 3), dtype=np.uint8), model_name='ArcFace',
                               detector_backend='skip', enforce_detection=False)

    def _load_features(self, pickle_path: str) -> Tuple[np.ndarray, List[str]]:

        with open(pickle_path, 'rb') as f:
            f_info = pickle.load(f)

        name_list = [item['identity_name'] for item in f_info]
        feature_list = [item['embedding'] for item in f_info]

        feature_array = np.array(feature_list)
        feature_norm = np.linalg.norm(feature_array, axis=1, keepdims=True)
        normalized_features = feature_array / feature_norm

        return normalized_features, name_list

    def _valid_face(self, face_info: dict) -> bool:
        w, h = face_info['facial_area']['w'], face_info['facial_area']['h']
        conf = face_info['confidence']
        return not (w > 700 or h > 700 or conf < constants.FACE_THRESHOLD
                    or w < 150 / constants.DIST_THRESHOLD or h < 150 / constants.DIST_THRESHOLD)

    def _compute_embedding(self, face_rgb: np.ndarray) -> np.ndarray:
        reps = DeepFace.represent(
            img_path=face_rgb,
            model_name=constants.MODEL_NAME,
            detector_backend='skip',
            enforce_detection=constants.ENFORCE_DETECTION
        )
        return reps[0]['embedding'] if reps and reps[0].get("embedding") else None

    def _match_identity(self, embedding: np.ndarray) -> Tuple[str, float]:

        source_embedding = np.array(embedding)
        source_length = np.linalg.norm(source_embedding)

        if source_length == 0:
            return "Unknown", float('inf')

        cosine_similarities = np.dot(self.db_features, source_embedding) / source_length
        cosine_distances = 1 - cosine_similarities

        min_index = np.argmin(cosine_distances)
        min_distance = cosine_distances[min_index]
        matched_name = self.db_names[min_index]

        return matched_name, min_distance

    @staticmethod
    def expand_bbox(x, y, w, h, img_shape, expand_rate):
        cx, cy = x + w / 2, y + h / 2
        new_w, new_h = w * (1 + expand_rate), h * (1 + expand_rate)
        new_x1, new_y1 = int(max(cx - new_w / 2, 0)), int(max(cy - new_h / 2, 0))
        new_x2, new_y2 = int(min(cx + new_w / 2, img_shape[1])), int(min(cy + new_h / 2, img_shape[0]))
        return new_x1, new_y1, new_x2, new_y2

    def _detect_face(self, img, expand_rate=0.2):
        height, width, _ = img.shape
        hb, wb = 25, 25
        img = cv2.copyMakeBorder(img, hb, hb, wb, wb, cv2.BORDER_CONSTANT, value=[0, 0, 0])
        with open(os.devnull, "w") as f, contextlib.redirect_stdout(f), contextlib.redirect_stderr(f):
            facial_areas = self.face_detector.detect_faces(img)

        results = []
        for fa in facial_areas:
            x, y, w, h = fa.x, fa.y, fa.w, fa.h
            left_eye, right_eye, confidence = fa.left_eye, fa.right_eye, fa.confidence
            x1, y1, x2, y2 = self.expand_bbox(x, y, w, h, img.shape, expand_rate)
            sub_img = img[y1:y2, x1:x2]
            aligned_img, angle = align_img_wrt_eyes(img=sub_img, left_eye=(left_eye[0] - x1, left_eye[1] - y1),
                                                    right_eye=(right_eye[0] - x1, right_eye[1] - y1))
            r_x1, r_y1, r_x2, r_y2 = project_facial_area(facial_area=(x - x1, y - y1, x + w - x1, y + h - y1),
                                                         angle=angle, size=(sub_img.shape[0], sub_img.shape[1]))
            detected_face = aligned_img[int(r_y1): int(r_y2), int(r_x1): int(r_x2)]

            x, y = x - wb, y - hb
            if detected_face.shape[0] == 0 or detected_face.shape[1] == 0:
                continue
            x, y, w, h = max(0, int(x)), max(0, int(y)), min(width - x - 1, int(w)), min(height - y - 1, int(h))
            results.append({'face': detected_face, 'facial_area': {'x': x, 'y': y, 'w': w, 'h': h},
                            'confidence': round(confidence, 2)})
        return results

    def find_person(self, img: np.ndarray, target_name: str, depth_image: np.ndarray) -> Tuple[bool, float, tuple]:
        # Detect if target person exists in image
        faces = self._detect_face(img)
        for face in faces:
            if not self._valid_face(face):
                continue

            embedding = self._compute_embedding(face['face'])
            if embedding is None:
                continue

            name, distance = self._match_identity(embedding)
            print(f"name: {name}, distance: {distance}")
            if name == target_name and distance <= constants.DIFF_THRESHOLD:
                # center_x = face['facial_area']['x'] + face['facial_area']['w'] / 2
                center_x = int(face['facial_area']['x'] + face['facial_area']['w'] / 2)
                angle = np.arctan((center_x - constants.CX) / constants.FX)
                center_y = int(face['facial_area']['y'] + face['facial_area']['h'] / 2)

                if depth_image is not None:
                    z = depth_image[center_y, center_x] / 1000.0
                    x = (center_x - constants.CX) * z / constants.FX
                    y = (center_y - constants.CY) * z / constants.FY
                    position = (x, y, z)
                else:
                    position = None
                return True, angle, position

        return False, 0.0, None

    def detect_faces(self, img: np.ndarray) -> List[List]:
        # Detect all faces in image

        result = []
        faces = self._detect_face(img)

        for face in faces:
            area = face['facial_area']
            x, y, w, h = area['x'], area['y'], area['w'], area['h']
            angle = np.arctan((x + w / 2 - constants.CX) / constants.FX)

            if not self._valid_face(face):
                if w < 150 / constants.DIST_THRESHOLD or h < 150 / constants.DIST_THRESHOLD:
                    result.append([x, y, x + w, y + h, 'Too Far', 0, angle])
                continue

            embedding = self._compute_embedding(face['face'])
            if embedding is None:
                result.append([x, y, x + w, y + h, 'Fail', 0, angle])
                continue

            name, distance = self._match_identity(embedding)
            label = name if distance <= constants.DIFF_THRESHOLD else 'Unknown'
            result.append([x, y, x + w, y + h, label, distance, angle])

        return result

    @staticmethod
    def visualize(img: np.ndarray, detections: List[List]) -> np.ndarray:

        annotated = img.copy()
        for x1, y1, x2, y2, name, conf, rad in detections:
            x1, y1, x2, y2 = map(round, [x1, y1, x2, y2])
            color = (0, 0, 255) if name in ['Too Far', 'Fail', 'Unknown'] else (0, 255, 0)
            label = f"{name}: {conf:.2f} {rad * 57.3:.1f} deg"
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
            cv2.putText(annotated, label, (x1, y1 - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
        return annotated


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        raise ValueError("Please specify image path")
    image_path = sys.argv[1]
    TARGET_NAME = "zhengyou"
    rgb_image = cv2.imread(image_path)

    # start_time = time.time()
    detector = DeepfaceDetection()
    start_time = time.time()
    found, angle, _ = detector.find_person(rgb_image, TARGET_NAME, None)

    elapsed_time = time.time() - start_time
    print(f"Time spent: {elapsed_time:.3f} seconds")

    if found:
        print(f"Found {TARGET_NAME}, angle offset: {angle:.3f} rad ({angle * 57.3:.1f} deg)")

        try:
            from embodied_perception_msgs_ros1.msg import RobotActionRequest
            import rospy
            pub = rospy.Publisher('/robot_action_request', RobotActionRequest, queue_size=10)
            rospy.init_node('face_angle_sender', anonymous=True)
            msg = RobotActionRequest()

            if angle > 0:
                msg.cmd_id = 13  # TURN_RIGHT
            else:
                msg.cmd_id = 12  # TURN_LEFT
            msg.cmd_param = abs(angle)
            pub.publish(msg)
            print(f"Published RobotActionRequest: cmd_id={msg.cmd_id}, cmd_param={msg.cmd_param}")

        except Exception as e:  # pylint: disable=broad-except
            print(f"Fail: {e}")

    else:
        print(f"Not found {TARGET_NAME}")
