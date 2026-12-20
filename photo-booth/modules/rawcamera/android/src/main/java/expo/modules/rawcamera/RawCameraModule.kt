package expo.modules.rawcamera

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageFormat
import android.graphics.Matrix
import android.graphics.Rect
import android.graphics.YuvImage
import android.hardware.camera2.CameraAccessException
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureFailure
import android.hardware.camera2.CaptureRequest
import android.hardware.camera2.TotalCaptureResult
import android.media.Image
import android.media.ImageReader
import android.os.Handler
import android.os.HandlerThread
import android.util.Log
import android.view.Surface
import android.view.WindowManager
import android.util.Size
import expo.modules.kotlin.functions.Coroutine
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

private const val TAG = "CAMPROBE"
private const val WAIT_MS = 6000L

/** Frames let go before the one kept, so auto exposure has settled. */
private const val SETTLE_FRAMES = 2

/**
 * Raw frames from the camera, for a camera whose own JPEG still fails (the
 * Magic Mirror's external camera: its HAL cannot convert the V4L2 frame a JPEG
 * still needs, but streams YUV frames at every size, 4K included).
 *
 * `capture` asks Camera2 for YUV_420_888 frames into an ImageReader, which has
 * no BLOB/JPEG stream for the HAL to fail on, takes one after the exposure has
 * settled, turns it upright (sensor orientation and the display's rotation)
 * and, for the front camera, mirrors it like the preview, and saves a JPEG.
 * The camera must be free: the app's preview is paused while this runs.
 *
 * `probe` is the diagnostic that found this: it tries every YUV size.
 */
class RawCameraModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("RawCamera")

    AsyncFunction("probe") Coroutine { outDir: String -> withContext(Dispatchers.IO) { run(outDir) } }

    /** `facing` "front" | "back"; `size` "2560x1440"; `uri` a file:// path to write. Resolves to the saved size. */
    AsyncFunction("capture") Coroutine { facing: String, size: String, uri: String, mirror: Boolean ->
      withContext(Dispatchers.IO) { capture(facing, size, uri, mirror) }
    }
  }

  private fun capture(facing: String, size: String, uri: String, mirror: Boolean): Map<String, Int> {
    val ctx = appContext.reactContext ?: throw IllegalStateException("no react context")
    val parts = size.split("x")
    val want = Size(parts[0].toInt(), parts[1].toInt())
    val manager = ctx.getSystemService(Context.CAMERA_SERVICE) as CameraManager
    val lens = if (facing == "front") CameraCharacteristics.LENS_FACING_FRONT else CameraCharacteristics.LENS_FACING_BACK
    val id = manager.cameraIdList.firstOrNull { manager.getCameraCharacteristics(it).get(CameraCharacteristics.LENS_FACING) == lens }
      ?: manager.cameraIdList.firstOrNull() ?: throw IllegalStateException("no camera")
    val chars = manager.getCameraCharacteristics(id)
    val sensor = chars.get(CameraCharacteristics.SENSOR_ORIENTATION) ?: 0
    val front = chars.get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_FRONT
    val display = when ((ctx.getSystemService(Context.WINDOW_SERVICE) as WindowManager).defaultDisplay.rotation) {
      Surface.ROTATION_90 -> 90
      Surface.ROTATION_180 -> 180
      Surface.ROTATION_270 -> 270
      else -> 0
    }
    // Android's rule for turning a sensor frame upright on screen.
    val rotation = if (front) (sensor + display) % 360 else (sensor - display + 360) % 360

    val thread = HandlerThread("rawcamera").also { it.start() }
    val handler = Handler(thread.looper)
    try {
      val device = openWithRetry(manager, id, handler) ?: throw IllegalStateException("camera would not open")
      try {
        val jpeg = firstFrame(device, want, handler) ?: throw IllegalStateException("no frame from the camera")
        val bitmap = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size)
        val m = Matrix().apply {
          postRotate(rotation.toFloat())
          if (mirror) postScale(-1f, 1f)
        }
        val turned = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, m, true)
        File(uri.removePrefix("file://")).outputStream().use { turned.compress(Bitmap.CompressFormat.JPEG, 92, it) }
        Log.i(TAG, "captured ${want.width}x${want.height} sensor=$sensor display=$display rotation=$rotation -> ${turned.width}x${turned.height}")
        return mapOf("width" to turned.width, "height" to turned.height)
      } finally {
        device.close()
      }
    } finally {
      thread.quitSafely()
    }
  }

  /** The preview that held the camera may take a moment to let go of it. */
  private fun openWithRetry(manager: CameraManager, id: String, handler: Handler): CameraDevice? {
    repeat(10) {
      val device = open(manager, id, handler) { Log.i(TAG, it) }
      if (device != null) return device
      Thread.sleep(300)
    }
    return null
  }

  /** A frame from a short stream: the first ones are skipped so exposure and focus have settled. */
  @Suppress("DEPRECATION")
  private fun firstFrame(device: CameraDevice, size: Size, handler: Handler): ByteArray? {
    val reader = ImageReader.newInstance(size.width, size.height, ImageFormat.YUV_420_888, 3)
    val got = CountDownLatch(1)
    var frames = 0
    var jpeg: ByteArray? = null
    reader.setOnImageAvailableListener({ r ->
      val image = r.acquireLatestImage() ?: return@setOnImageAvailableListener
      try {
        if (++frames > SETTLE_FRAMES && jpeg == null) {
          jpeg = toJpeg(image)
          got.countDown()
        }
      } catch (e: Exception) {
        Log.w(TAG, "frame convert failed: ${e.message}")
      } finally {
        image.close()
      }
    }, handler)
    var session: CameraCaptureSession? = null
    try {
      val ready = CountDownLatch(1)
      device.createCaptureSession(listOf(reader.surface), object : CameraCaptureSession.StateCallback() {
        override fun onConfigured(s: CameraCaptureSession) {
          session = s
          ready.countDown()
        }
        override fun onConfigureFailed(s: CameraCaptureSession) {
          ready.countDown()
        }
      }, handler)
      ready.await(WAIT_MS, TimeUnit.MILLISECONDS)
      val s = session ?: return null
      val request = device.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW).apply { addTarget(reader.surface) }.build()
      s.setRepeatingRequest(request, null, handler)
      got.await(WAIT_MS, TimeUnit.MILLISECONDS)
      return jpeg
    } finally {
      try {
        session?.stopRepeating()
        session?.close()
      } catch (_: Exception) {
      }
      reader.close()
    }
  }

  private fun run(outDir: String): String {
    val ctx = appContext.reactContext ?: return "no react context"
    val out = StringBuilder()
    fun say(s: String) {
      Log.i(TAG, s)
      out.appendLine(s)
    }

    val manager = ctx.getSystemService(Context.CAMERA_SERVICE) as CameraManager
    val id = manager.cameraIdList.firstOrNull() ?: return "no camera"
    val chars = manager.getCameraCharacteristics(id)
    val map = chars.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP) ?: return "no stream map"
    say("camera $id, hardware level ${chars.get(CameraCharacteristics.INFO_SUPPORTED_HARDWARE_LEVEL)}")
    say("output formats: ${map.outputFormats.joinToString { formatName(it) }}")
    val sizes = map.getOutputSizes(ImageFormat.YUV_420_888)?.sortedByDescending { it.width * it.height } ?: emptyList()
    say("YUV_420_888 sizes: ${sizes.joinToString { "${it.width}x${it.height}" }}")
    // The app's own folder on shared storage: unlike the cache, adb can read it.
    val dir = File(ctx.getExternalFilesDir(null) ?: File(outDir), "rawcamera").also { it.mkdirs() }
    say("pictures in ${dir.absolutePath}")

    val thread = HandlerThread("rawcamera").also { it.start() }
    val handler = Handler(thread.looper)
    try {
      val device = open(manager, id, handler, ::say) ?: return out.toString()
      try {
        for (size in sizes) say(attempt(device, size, handler, dir.absolutePath))
      } finally {
        device.close()
      }
    } finally {
      thread.quitSafely()
    }
    say("done")
    return out.toString()
  }

  @SuppressLint("MissingPermission")
  private fun open(manager: CameraManager, id: String, handler: Handler, say: (String) -> Unit): CameraDevice? {
    val latch = CountDownLatch(1)
    var device: CameraDevice? = null
    try {
      manager.openCamera(id, object : CameraDevice.StateCallback() {
        override fun onOpened(camera: CameraDevice) {
          device = camera
          latch.countDown()
        }
        override fun onDisconnected(camera: CameraDevice) {
          camera.close()
          latch.countDown()
        }
        override fun onError(camera: CameraDevice, error: Int) {
          say("open error $error")
          camera.close()
          latch.countDown()
        }
      }, handler)
    } catch (e: CameraAccessException) {
      say("open failed: ${e.message}")
      return null
    }
    if (!latch.await(WAIT_MS, TimeUnit.MILLISECONDS)) say("open timed out")
    return device
  }

  /** One frame at `size`; the line says what happened and how long it took. */
  @Suppress("DEPRECATION")
  private fun attempt(device: CameraDevice, size: Size, handler: Handler, outDir: String): String {
    val label = "${size.width}x${size.height}"
    val started = System.nanoTime()
    val reader = ImageReader.newInstance(size.width, size.height, ImageFormat.YUV_420_888, 2)
    val got = CountDownLatch(1)
    var jpegFile: File? = null
    var failure: String? = null
    reader.setOnImageAvailableListener({ r ->
      val image = r.acquireLatestImage() ?: return@setOnImageAvailableListener
      try {
        if (jpegFile == null) {
          jpegFile = File(outDir, "probe-$label.jpg").also { it.writeBytes(toJpeg(image)) }
          got.countDown()
        }
      } catch (e: Exception) {
        failure = "convert: ${e.message}"
        got.countDown()
      } finally {
        image.close()
      }
    }, handler)

    var session: CameraCaptureSession? = null
    try {
      val ready = CountDownLatch(1)
      device.createCaptureSession(listOf(reader.surface), object : CameraCaptureSession.StateCallback() {
        override fun onConfigured(s: CameraCaptureSession) {
          session = s
          ready.countDown()
        }
        override fun onConfigureFailed(s: CameraCaptureSession) {
          failure = "configure failed"
          ready.countDown()
        }
      }, handler)
      if (!ready.await(WAIT_MS, TimeUnit.MILLISECONDS)) failure = failure ?: "configure timed out"
      val s = session
      if (s != null) {
        val request = device.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW).apply { addTarget(reader.surface) }.build()
        // A repeating request, as a preview does: it is what this camera is known to answer.
        s.setRepeatingRequest(request, object : CameraCaptureSession.CaptureCallback() {
          override fun onCaptureFailed(session: CameraCaptureSession, request: CaptureRequest, f: CaptureFailure) {
            failure = "capture failed (reason ${f.reason})"
          }
          override fun onCaptureCompleted(session: CameraCaptureSession, request: CaptureRequest, result: TotalCaptureResult) {}
        }, handler)
        got.await(WAIT_MS, TimeUnit.MILLISECONDS)
      }
    } catch (e: Exception) {
      failure = "${e.javaClass.simpleName}: ${e.message}"
    } finally {
      try {
        session?.stopRepeating()
        session?.close()
      } catch (_: Exception) {
      }
      reader.close()
    }
    Thread.sleep(300)
    val ms = (System.nanoTime() - started) / 1_000_000
    val file = jpegFile
    return if (file != null) "OK   $label  ${ms} ms  ${file.length() / 1024} KB" else "FAIL $label  ${ms} ms  ${failure ?: "no frame in ${WAIT_MS} ms"}"
  }

  private fun formatName(f: Int) = when (f) {
    ImageFormat.JPEG -> "JPEG"
    ImageFormat.YUV_420_888 -> "YUV_420_888"
    ImageFormat.NV21 -> "NV21"
    ImageFormat.YUY2 -> "YUY2"
    ImageFormat.YV12 -> "YV12"
    ImageFormat.PRIVATE -> "PRIVATE"
    else -> "format $f"
  }

  /** The frame as a JPEG (YUV_420_888 → NV21 → YuvImage), honouring the planes' strides. */
  private fun toJpeg(image: Image): ByteArray {
    val w = image.width
    val h = image.height
    val nv21 = ByteArray(w * h * 3 / 2)
    val y = image.planes[0]
    var pos = 0
    for (row in 0 until h) {
      for (col in 0 until w) nv21[pos++] = y.buffer.get(row * y.rowStride + col * y.pixelStride)
    }
    val u = image.planes[1]
    val v = image.planes[2]
    for (row in 0 until h / 2) {
      for (col in 0 until w / 2) {
        nv21[pos++] = v.buffer.get(row * v.rowStride + col * v.pixelStride)
        nv21[pos++] = u.buffer.get(row * u.rowStride + col * u.pixelStride)
      }
    }
    val bytes = ByteArrayOutputStream()
    YuvImage(nv21, ImageFormat.NV21, w, h, null).compressToJpeg(Rect(0, 0, w, h), 92, bytes)
    return bytes.toByteArray()
  }
}
