import cv2
import threading
import time
import urllib.request
import urllib.error
import base64
import os
from datetime import datetime
from detection import detect_objects
from database import add_detection, get_setting, get_appdata_path

def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}")

def get_screenshots_path():
    base = get_appdata_path()
    screens_dir = os.path.join(base, 'screenshots')
    os.makedirs(screens_dir, exist_ok=True)
    return screens_dir

class CameraThread(threading.Thread):
    def __init__(self, device):
        super().__init__()
        self.device = device
        self.callbacks = []
        self.running = True
        self.cap = None
        self.last_detected_objects = set()
        self._stop_event = threading.Event()
        self.daemon = True  # Автоматическое завершение при выходе из главного процесса

    def register_callback(self, callback):
        if callback not in self.callbacks:
            self.callbacks.append(callback)

    def unregister_callback(self, callback):
        if callback in self.callbacks:
            self.callbacks.remove(callback)

    def run(self):
        conf_threshold = float(get_setting('confidence'))
        detect_every_n = int(get_setting('detect_every_n_frames'))

        while self.running:
            try:
                if self.device["type"] == "webcam":
                    self.cap = cv2.VideoCapture(0)
                    log(f"Запущена веб-камера {self.device['name']}")
                else:
                    url = self.device["url"]
                    cap = cv2.VideoCapture()
                    cap.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000)
                    cap.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, 3000)
                    if self.device["username"] and self.device["password"]:
                        auth_url = f"rtsp://{self.device['username']}:{self.device['password']}@{url.split('://')[1] if '://' in url else url}"
                        cap.open(auth_url, cv2.CAP_FFMPEG)
                    else:
                        cap.open(url, cv2.CAP_FFMPEG)
                    self.cap = cap
                    log(f"Запущена IP-камера {self.device['name']} по URL: {url}")

                if not self.cap.isOpened():
                    log(f"Ошибка: не удалось открыть камеру {self.device['name']}")
                    if self._wait(5):
                        continue
                    else:
                        break

                device_id = self.device["id"]
                frame_count = 0
                last_detection_frame = 0

                while self.running and self.cap.isOpened():
                    ret, frame = self._read_frame()
                    if not ret:
                        log(f"Потеря кадра на камере {self.device['name']}")
                        break

                    frame_count += 1
                    current_time = time.time()
                    date_str = time.strftime("%Y-%m-%d")
                    time_str = time.strftime("%H:%M:%S")

                    if frame_count - last_detection_frame >= detect_every_n:
                        last_detection_frame = frame_count
                        detections = detect_objects(frame)
                        for (x1, y1, x2, y2, class_name, conf) in detections:
                            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                            label = f"{class_name} {conf:.2f}"
                            cv2.putText(frame, label, (x1, y1-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0,255,0), 2)

                            obj_key = f"{class_name}_{device_id}"
                            if obj_key not in self.last_detected_objects:
                                self.last_detected_objects.add(obj_key)
                                add_detection(class_name, device_id)
                                log(f"Новое обнаружение: {class_name} на камере {self.device['name']}")
                                try:
                                    screens_dir = get_screenshots_path()
                                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
                                    filename = os.path.join(screens_dir, f"{self.device['name']}_{class_name}_{timestamp}.jpg")
                                    cv2.imwrite(filename, frame)
                                    log(f"Скриншот сохранён: {filename}")
                                except Exception as e:
                                    log(f"Ошибка сохранения скриншота: {e}")

                    fps = 1 / (time.time() - current_time) if (time.time() - current_time) > 0 else 0
                    cv2.putText(frame, f"FPS: {int(fps):03d}  {date_str} {time_str}", (10, 30),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0,0,255), 2)

                    for cb in self.callbacks:
                        cb(self.device["id"], frame.copy())

                    if self._wait(0.03):
                        break

            except Exception as e:
                log(f"Ошибка в потоке камеры {self.device['name']}: {e}")
            finally:
                if self.cap:
                    self.cap.release()
                    self.cap = None
            if self.running:
                log(f"Попытка переподключения камеры {self.device['name']} через 5 секунд...")
                if self._wait(5):
                    continue
                else:
                    break

        log(f"Поток камеры {self.device['name']} остановлен")

    def _read_frame(self):
        """чтение кадра с проверкой флага остановки."""
        if self.cap is None:
            return False, None
        if self.device["type"] != "webcam":
            start = time.time()
            while time.time() - start < 3.0:
                if not self.running:
                    return False, None
                if self.cap.grab():
                    ret, frame = self.cap.retrieve()
                    return ret, frame
                time.sleep(0.01)
            return False, None
        else:
            return self.cap.read()

    def _wait(self, seconds):
        """Ожидание с возможностью прерывания по событию _stop_event."""
        return self._stop_event.wait(seconds)

    def stop(self):
        """Немедленная остановка потока."""
        self.running = False
        self._stop_event.set()
        if self.cap is not None:
            try:
                self.cap.release()
            except:
                pass


def find_stream_url(ip, port, username=None, password=None, timeout=5):
    base_http = f"http://{ip}:{port}" if port else f"http://{ip}"
    base_rtsp = f"rtsp://{ip}:{port}" if port else f"rtsp://{ip}"
    if username and password:
        auth_http = f"http://{username}:{password}@{ip}:{port}" if port else f"http://{username}:{password}@{ip}"
        auth_rtsp = f"rtsp://{username}:{password}@{ip}:{port}" if port else f"rtsp://{username}:{password}@{ip}"
    else:
        auth_http = base_http
        auth_rtsp = base_rtsp

    candidates = [
        f"{base_http}/ISAPI/Streaming/channels/101/picture",
        f"{base_rtsp}/Streaming/Channels/101",
        f"{base_rtsp}/h264/ch1/main/av_stream",
        f"{base_http}/cgi-bin/snapshot.cgi?channel=1",
        f"{base_rtsp}/cam/realmonitor?channel=1&subtype=0",
        f"{base_rtsp}/onvif1",
        f"{base_http}/axis-cgi/mjpg/video.cgi",
        f"{base_http}/axis-cgi/jpg/image.cgi",
        f"{base_rtsp}/axis-media/media.amp",
        f"{base_rtsp}/live",
        f"{base_rtsp}/video.h264",
        f"{base_http}/video.mjpg",
    ]

    if username and password:
        for cand in list(candidates):
            if cand.startswith("http://") and not cand.startswith(auth_http):
                candidates.append(cand.replace(base_http, auth_http))
            elif cand.startswith("rtsp://") and not cand.startswith(auth_rtsp):
                candidates.append(cand.replace(base_rtsp, auth_rtsp))

    candidates = list(dict.fromkeys(candidates))

    def check_url(url):
        try:
            if url.startswith("http"):
                req = urllib.request.Request(url, method='HEAD')
                if username and password:
                    cred = base64.b64encode(f"{username}:{password}".encode()).decode()
                    req.add_header('Authorization', f'Basic {cred}')
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    if resp.status == 200:
                        content_type = resp.headers.get('Content-Type', '')
                        if 'image' in content_type or 'mjpeg' in content_type:
                            return True
            elif url.startswith("rtsp"):
                cap = cv2.VideoCapture()
                cap.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, timeout * 1000)
                cap.open(url, cv2.CAP_FFMPEG)
                if cap.isOpened():
                    ret, frame = cap.read()
                    cap.release()
                    return ret and frame is not None
        except Exception:
            pass
        return False

    for url in candidates:
        if check_url(url):
            return url
    return None