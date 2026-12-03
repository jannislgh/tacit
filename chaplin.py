import cv2
import time
from concurrent.futures import ThreadPoolExecutor
import os
import re
import subprocess


def find_camera_index(camera):
    """Kamera-Index fuer OpenCV ermitteln.

    `camera` ist entweder eine Zahl (direkter Index) oder ein Namensteil wie "FaceTime".
    OpenCV (AVFoundation) nummeriert die Kameras nach ihrer Unique ID sortiert,
    daher wird dieselbe Sortierung auf die Liste von system_profiler angewendet.
    """
    camera = str(camera).strip()
    if camera.isdigit():
        return int(camera)
    try:
        text = subprocess.run(["system_profiler", "SPCameraDataType"],
                              capture_output=True, text=True, timeout=20).stdout
    except Exception as e:
        print(f"Kameraliste nicht lesbar ({e}), nehme Kamera 0.")
        return 0
    cams = re.findall(r"^\s{4}(\S.*):\n(?:\s{6}.*\n)*?\s{6}Unique ID: (\S+)", text, re.M)
    cams.sort(key=lambda c: c[1])
    print("Gefundene Kameras: " + ", ".join(f"{i}={name}" for i, (name, _) in enumerate(cams)))
    for i, (name, _) in enumerate(cams):
        if camera.lower() in name.lower():
            print(f"Verwende Kamera {i}: {name}")
            return i
    print(f"Keine Kamera mit '{camera}' im Namen gefunden, nehme Kamera 0.")
    return 0


class Chaplin:
    def __init__(self, camera="FaceTime"):
        self.vsr_model = None
        self.camera_index = find_camera_index(camera)

        # flag to toggle recording
        self.recording = False

        # thread stuff
        self.executor = ThreadPoolExecutor(max_workers=1)

        # video params
        self.output_prefix = "webcam"
        self.res_factor = 3
        self.fps = 16
        self.frame_interval = 1 / self.fps
        self.frame_compression = 25

        # Transkript-Datei
        self.transcript_file = "transkript.txt"

    def toggle_recording(self):
        # Aufnahme an/aus (Leertaste im Kamerafenster)
        self.recording = not self.recording

    def perform_inference(self, video_path):
        # perform inference on the video with the vsr model
        output = self.vsr_model(video_path)

        # print the raw output to console
        print(f"\n\033[48;5;21m\033[97m\033[1m RAW OUTPUT \033[0m: {output}\n")

        # Rohtext zusaetzlich in eine Datei schreiben
        with open(self.transcript_file, "a", encoding="utf-8") as f:
            f.write(output + "\n")

        return {
            "output": output,
            "video_path": video_path
        }

    def start_webcam(self):
        # init webcam (auf macOS evtl. warten, bis der Kamerazugriff erlaubt wurde)
        cap = cv2.VideoCapture(self.camera_index)
        wait_until = time.time() + 60
        while not cap.isOpened() and time.time() < wait_until:
            print("Kamera nicht verfuegbar – bitte Kamerazugriff erlauben "
                  "(Systemeinstellungen > Datenschutz & Sicherheit > Kamera). Versuche erneut ...")
            cap.release()
            time.sleep(3)
            cap = cv2.VideoCapture(self.camera_index)
        if not cap.isOpened():
            raise SystemExit(
                "\nFEHLER: Kamera konnte nicht geoeffnet werden.\n"
                "Kamerazugriff fuer die Terminal-App erlauben "
                "(Systemeinstellungen > Datenschutz & Sicherheit > Kamera) und ./start.sh neu starten.")

        # set webcam resolution, and get frame dimensions
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640 // self.res_factor)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480 // self.res_factor)
        frame_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        frame_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

        last_frame_time = time.time()

        futures = []
        output_path = ""
        out = None
        frame_count = 0

        while True:
            key = cv2.waitKey(1) & 0xFF
            if key == ord(' '):
                self.toggle_recording()
                print("\n\033[1m" + ("● Aufnahme laeuft ..." if self.recording else "■ Aufnahme gestoppt, werte aus ...") + "\033[0m")
            if key == ord('q'):
                # remove any remaining videos that were saved to disk
                for file in os.listdir():
                    if file.startswith(self.output_prefix) and file.endswith('.mp4'):
                        os.remove(file)
                break

            current_time = time.time()

            # conditional ensures that the video is recorded at the correct frame rate
            if current_time - last_frame_time >= self.frame_interval:
                ret, frame = cap.read()
                if ret:
                    # frame compression
                    encode_param = [
                        int(cv2.IMWRITE_JPEG_QUALITY), self.frame_compression]
                    _, buffer = cv2.imencode('.jpg', frame, encode_param)
                    compressed_frame = cv2.imdecode(
                        buffer, cv2.IMREAD_GRAYSCALE)

                    if self.recording:
                        if out is None:
                            output_path = self.output_prefix + \
                                str(time.time_ns() // 1_000_000) + '.mp4'
                            out = cv2.VideoWriter(
                                output_path,
                                cv2.VideoWriter_fourcc(*'mp4v'),
                                self.fps,
                                (frame_width, frame_height),
                                False  # isColor
                            )

                        out.write(compressed_frame)

                        last_frame_time = current_time

                        # circle to indicate recording, only appears in the window and is not present in video saved to disk
                        cv2.circle(compressed_frame, (frame_width -
                                                      20, 20), 10, (0, 0, 0), -1)

                        frame_count += 1
                    # check if not recording AND video is at least 2 seconds long
                    elif not self.recording and frame_count > 0:
                        if out is not None:
                            out.release()

                        # only run inference if the video is at least 2 seconds long
                        if frame_count >= self.fps * 2:
                            futures.append(self.executor.submit(
                                self.perform_inference, output_path))
                        else:
                            os.remove(output_path)

                        output_path = self.output_prefix + \
                            str(time.time_ns() // 1_000_000) + '.mp4'
                        out = cv2.VideoWriter(
                            output_path,
                            cv2.VideoWriter_fourcc(*'mp4v'),
                            self.fps,
                            (frame_width, frame_height),
                            False  # isColor
                        )

                        frame_count = 0

                    # display the frame in the window
                    cv2.imshow('Lippenlesen (Leertaste = Aufnahme an/aus, q = Ende)', cv2.flip(compressed_frame, 1))

            # ensures that videos are handled in the order they were recorded
            for fut in futures:
                if fut.done():
                    result = fut.result()
                    # once done processing, delete the video with the video path
                    os.remove(result["video_path"])
                    futures.remove(fut)
                else:
                    break

        # release everything
        cap.release()
        if out:
            out.release()
        cv2.destroyAllWindows()

        # shutdown executor
        self.executor.shutdown(wait=True)
