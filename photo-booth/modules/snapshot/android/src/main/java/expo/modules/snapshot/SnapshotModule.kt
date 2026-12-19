package expo.modules.snapshot

import android.graphics.Bitmap
import android.graphics.Matrix
import android.graphics.Rect
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.view.PixelCopy
import android.view.SurfaceView
import android.view.TextureView
import android.view.View
import android.view.ViewGroup
import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.functions.Coroutine
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import java.io.File
import kotlin.coroutines.resume

/**
 * Copies a region of what is on screen into a JPEG.
 *
 * The fallback for a camera whose own still capture does not work (the Magic
 * Mirror's external camera fails every size through Camera2): the live preview
 * is a perfectly good picture, so the app photographs the preview instead.
 *
 * A camera preview is a SurfaceView, a layer of its own that a copy of the
 * window leaves black, so the SurfaceView under the region is found and copied
 * itself (which also leaves the app's overlays out of the picture). A
 * TextureView, or no camera view at all, is copied from the window.
 */
class SnapshotModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("Snapshot")

    /** `x`, `y`, `width`, `height` in window pixels; `uri` a file:// path to write. */
    AsyncFunction("grab") Coroutine { x: Int, y: Int, width: Int, height: Int, quality: Int, uri: String ->
      val window = appContext.currentActivity?.window
        ?: throw CodedException("ERR_SNAPSHOT", "No window to copy from", null)
      val decor = window.decorView
      val region = Rect(x, y, x + width, y + height)
      if (!region.intersect(0, 0, decor.width, decor.height) || region.width() < 2 || region.height() < 2) {
        throw CodedException("ERR_SNAPSHOT", "The region is outside the window", null)
      }
      // Views are read, and copied from, on the main thread.
      val bitmap = withContext(Dispatchers.Main) {
        val camera = findCameraView(decor, region)
        val copy = if (camera is SurfaceView) copySurface(camera, region) else copyWindow(window, region)
        if (camera != null && mirroredOnScreen(camera)) {
          // The preview is shown flipped (a front camera's selfie view), but its surface is not: match what the guest saw.
          val flipped = Bitmap.createBitmap(copy, 0, 0, copy.width, copy.height, Matrix().apply { preScale(-1f, 1f) }, false)
          copy.recycle()
          flipped
        } else {
          copy
        }
      }
      withContext(Dispatchers.IO) {
        val path = Uri.parse(uri).path ?: throw CodedException("ERR_SNAPSHOT", "Bad file path", null)
        File(path).outputStream().use { bitmap.compress(Bitmap.CompressFormat.JPEG, quality, it) }
      }
      val size = mapOf("width" to bitmap.width, "height" to bitmap.height)
      bitmap.recycle()
      size
    }
  }

  private fun onScreen(v: View): Rect {
    val at = IntArray(2)
    v.getLocationInWindow(at)
    return Rect(at[0], at[1], at[0] + v.width, at[1] + v.height)
  }

  /** The SurfaceView or TextureView that covers most of `region`, or null. */
  private fun findCameraView(root: View, region: Rect): View? {
    var best: View? = null
    var bestArea = 0
    fun walk(v: View) {
      if ((v is SurfaceView || v is TextureView) && v.isShown) {
        val r = onScreen(v)
        if (r.intersect(region)) {
          val area = r.width() * r.height()
          if (area > bestArea) {
            best = v
            bestArea = area
          }
        }
      }
      if (v is ViewGroup) for (i in 0 until v.childCount) walk(v.getChildAt(i))
    }
    walk(root)
    return best
  }

  /** True when the view, or one of its parents, is flipped horizontally. */
  private fun mirroredOnScreen(view: View): Boolean {
    var flips = 0
    var v: View? = view
    while (v != null) {
      if (v.scaleX < 0) flips++
      v = v.parent as? View
    }
    return flips % 2 == 1
  }

  private suspend fun copySurface(surface: SurfaceView, region: Rect): Bitmap {
    val at = onScreen(surface)
    // The part of the surface inside the region, in the surface's own pixels.
    val inside = Rect(region).apply { intersect(at) }
    val src = Rect(inside).apply { offset(-at.left, -at.top) }
    val bitmap = Bitmap.createBitmap(src.width(), src.height(), Bitmap.Config.ARGB_8888)
    val result = suspendCancellableCoroutine { cont ->
      PixelCopy.request(surface, src, bitmap, { cont.resume(it) }, Handler(Looper.getMainLooper()))
    }
    if (result != PixelCopy.SUCCESS) {
      bitmap.recycle()
      throw CodedException("ERR_SNAPSHOT", "PixelCopy of the camera surface failed with code $result", null)
    }
    return bitmap
  }

  private suspend fun copyWindow(window: android.view.Window, region: Rect): Bitmap {
    val bitmap = Bitmap.createBitmap(region.width(), region.height(), Bitmap.Config.ARGB_8888)
    val result = suspendCancellableCoroutine { cont ->
      PixelCopy.request(window, region, bitmap, { cont.resume(it) }, Handler(Looper.getMainLooper()))
    }
    if (result != PixelCopy.SUCCESS) {
      bitmap.recycle()
      throw CodedException("ERR_SNAPSHOT", "PixelCopy failed with code $result", null)
    }
    return bitmap
  }
}
