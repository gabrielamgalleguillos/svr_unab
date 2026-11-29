"""Verificación facial 1:1 en el servidor (DeepFace).

El navegador solo guía la captura; el resultado se calcula siempre aquí.
Configuración elegida en S1-00 (ver BIOMETRIA_* en settings/base.py).
"""
import io
import logging
import time
from dataclasses import dataclass

import numpy as np
from django.conf import settings
from PIL import Image, ImageOps, UnidentifiedImageError

logger = logging.getLogger(__name__)

FORMATOS_PERMITIDOS = {"JPEG", "PNG", "WEBP"}


class ImagenInvalida(Exception):
    pass


def preparar(datos: bytes, max_lado: int | None = None) -> bytes:
    """Valida la imagen, corrige la orientación, la reduce (1024 px por defecto) y la deja en JPEG.
    Además de acelerar la comparación, elimina los metadatos EXIF (ubicación, modelo del teléfono)."""
    max_lado = max_lado or settings.BIOMETRIA_MAX_LADO_PX
    if len(datos) > settings.BIOMETRIA_MAX_BYTES:
        raise ImagenInvalida("La imagen es demasiado grande.")
    try:
        imagen = Image.open(io.BytesIO(datos))
        formato = imagen.format
        imagen = ImageOps.exif_transpose(imagen).convert("RGB")
    except (UnidentifiedImageError, OSError):
        raise ImagenInvalida("El archivo no es una imagen válida.")
    if formato not in FORMATOS_PERMITIDOS:
        raise ImagenInvalida("Formato de imagen no permitido.")
    if min(imagen.size) < 200:
        raise ImagenInvalida("La imagen tiene muy poca resolución.")
    imagen.thumbnail((max_lado, max_lado))
    salida = io.BytesIO()
    imagen.save(salida, "JPEG", quality=90)
    return salida.getvalue()


def _a_bgr(jpeg: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(jpeg)).convert("RGB"))[:, :, ::-1].copy()


@dataclass
class Resultado:
    coincide: bool
    distancia: float | None
    umbral: float
    antispoofing_real: bool | None
    antispoofing_puntaje: float | None
    duracion_ms: int
    version_deepface: str
    error: str = ""
    detector_cedula: str = ""


def comparar(referencia_jpeg: bytes, selfie_jpeg: bytes,
             detectores_referencia: list[str] | None = None) -> Resultado:
    """Compara la foto de referencia con la selfie.

    Por defecto la referencia es la cédula; la verificación diaria usa la selfie del
    enrolamiento e indica sus propios detectores.

    El anti-spoofing se aplica solo a la selfie (decisión DT-10): la foto de la cédula
    es por definición una foto de una foto y el detector la marcaría como falsa.
    """
    import deepface
    from deepface import DeepFace  # import diferido: carga TensorFlow (varios segundos)

    inicio = time.perf_counter()
    umbral = settings.BIOMETRIA_UMBRAL
    base = dict(umbral=umbral, version_deepface=deepface.__version__)
    selfie = _a_bgr(selfie_jpeg)
    try:
        caras = DeepFace.extract_faces(selfie, detector_backend=settings.BIOMETRIA_DETECTOR,
                                       anti_spoofing=True)
    except ValueError:
        return Resultado(False, None, antispoofing_real=None, antispoofing_puntaje=None,
                         duracion_ms=_ms(inicio), error="No se detectó un rostro en la selfie.",
                         **base)
    cara = _mayor(caras)
    real, puntaje = bool(cara["is_real"]), float(cara["antispoof_score"])

    # Cada imagen con su propio detector; luego distancia coseno entre los vectores faciales
    emb_selfie = _vector(DeepFace, selfie, settings.BIOMETRIA_DETECTOR)
    referencia = _a_bgr(referencia_jpeg)
    emb_cedula, detector_cedula = None, ""
    for detector in detectores_referencia or settings.BIOMETRIA_DETECTORES_CEDULA:
        emb_cedula = _vector(DeepFace, referencia, detector)
        if emb_cedula is not None:
            detector_cedula = detector
            break
    if emb_cedula is None or emb_selfie is None:
        donde = "la imagen de referencia" if emb_cedula is None else "la selfie"
        return Resultado(False, None, antispoofing_real=real, antispoofing_puntaje=puntaje,
                         duracion_ms=_ms(inicio), error=f"No se detectó un rostro en {donde}.",
                         **base)
    distancia = _distancia_coseno(emb_cedula, emb_selfie)
    return Resultado(coincide=distancia <= umbral and real, distancia=distancia,
                     antispoofing_real=real, antispoofing_puntaje=puntaje,
                     duracion_ms=_ms(inicio), detector_cedula=detector_cedula,
                     error="" if real else "La selfie no superó la prueba anti-suplantación.",
                     **base)


def precalentar() -> None:
    """Tarea de django-q2: carga TensorFlow y los modelos en el proceso que la ejecuta.

    La primera comparación de cada proceso tardaba decenas de segundos en cargarlos; al
    encolar esta tarea cuando la persona empieza (consentimiento o RUN), la carga ocurre
    mientras ella toma las fotos. DeepFace guarda los modelos en memoria por proceso.
    """
    from deepface import DeepFace

    vacia = np.full((224, 224, 3), 128, dtype=np.uint8)
    DeepFace.build_model(settings.BIOMETRIA_MODELO)
    for detector in {settings.BIOMETRIA_DETECTOR, *settings.BIOMETRIA_DETECTORES_CEDULA}:
        try:
            DeepFace.extract_faces(vacia, detector_backend=detector, enforce_detection=False,
                                   anti_spoofing=detector == settings.BIOMETRIA_DETECTOR)
        except Exception:  # noqa: BLE001 - es solo una carga anticipada
            logger.debug("No se pudo precargar el detector %s", detector)


def encolar_precalentamiento() -> None:
    """Una tarea por proceso de la cola, para que cualquiera quede listo."""
    from django_q.tasks import async_task
    for _ in range(settings.Q_CLUSTER.get("workers", 1)):
        async_task("apps.biometria.servicio.precalentar", task_name="precalentar-biometria")


def _mayor(caras: list[dict]) -> dict:
    return max(caras, key=lambda c: c["facial_area"]["w"] * c["facial_area"]["h"])


def _vector(DeepFace, imagen: np.ndarray, detector: str) -> list[float] | None:
    try:
        caras = DeepFace.represent(imagen, model_name=settings.BIOMETRIA_MODELO,
                                   detector_backend=detector)
    except ValueError:  # no hay rostro
        return None
    return _mayor(caras)["embedding"]


def _distancia_coseno(a, b) -> float:
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    return float(1 - a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))


def _ms(inicio: float) -> int:
    return int((time.perf_counter() - inicio) * 1000)
