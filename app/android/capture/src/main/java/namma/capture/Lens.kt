package namma.capture

import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraMetadata
import android.hardware.camera2.CaptureRequest
import android.hardware.camera2.CaptureResult
import android.hardware.camera2.TotalCaptureResult
import android.hardware.camera2.params.MeteringRectangle
import namma.core.Exposure

/** Exposure, white balance and focus of a recording, the same for both recorders (CameraRig, ArRig).
 *  LOCK fixes all three. While filming the focus alone can be freed and fixed again on something else (owner, 15 Dec: fine details
 *  nearby), by Unlock focus and then Lock focus or a tap on the
 *  picture (a tap does nothing while the focus is locked), and undone; exposure and white balance stay as they were, so the video's brightness never jumps. */
class Lens(private val chars: CameraCharacteristics) {
    enum class Focus { FREE, SPOT, FIXED }                             // following by itself | searching at a tapped point | fixed

    @Volatile var locked = false; private set
    @Volatile var manual: Exposure.Pick? = null; private set
    @Volatile var focus = Focus.FREE; private set
    @Volatile var distance: Float? = null; private set                 // dioptres (1 / metres), when fixed
    @Volatile private var spot: MeteringRectangle? = null
    @Volatile private var trigger = false
    @Volatile private var spotFrames = 0
    @Volatile var last: TotalCaptureResult? = null; private set

    /** The fixed focus before the last change, for Undo. */
    @Volatile var before: Float? = null; private set

    private val canFocus = (chars.get(CameraCharacteristics.LENS_INFO_MINIMUM_FOCUS_DISTANCE) ?: 0f) > 0f

    /** LOCK / UNLOCK of everything (before filming). */
    fun lock(on: Boolean): Exposure.Pick? {
        manual = null
        val canManual = chars.get(CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES)?.contains(CameraMetadata.REQUEST_AVAILABLE_CAPABILITIES_MANUAL_SENSOR) == true
        val ns = last?.get(CaptureResult.SENSOR_EXPOSURE_TIME); val iso = last?.get(CaptureResult.SENSOR_SENSITIVITY)
        val isoR = chars.get(CameraCharacteristics.SENSOR_INFO_SENSITIVITY_RANGE); val nsR = chars.get(CameraCharacteristics.SENSOR_INFO_EXPOSURE_TIME_RANGE)
        if (on && canManual && ns != null && iso != null && isoR != null && nsR != null)
            manual = Exposure.pick(ns, iso, isoR.lower, isoR.upper, nsR.lower, minOf(nsR.upper, 33_333_333L),
                if (last?.get(CaptureResult.STATISTICS_SCENE_FLICKER) == CaptureResult.STATISTICS_SCENE_FLICKER_60HZ) 60 else 50)
        locked = on; before = null
        if (on) fixFocus() else freeFocus()
        return manual
    }

    fun freeFocus() { if (focus == Focus.FIXED) before = distance; focus = Focus.FREE; distance = null; spot = null }

    /** Fix the focus where it is now. */
    fun fixFocus() { distance = last?.get(CaptureResult.LENS_FOCUS_DISTANCE); spot = null; focus = if (canFocus && distance != null) Focus.FIXED else Focus.FREE }

    /** Back to the focus before the last Unlock. False: nothing to go back to. */
    fun undoFocus(): Boolean { val d = before ?: return false; before = null; distance = d; spot = null; focus = Focus.FIXED; return true }

    /** Focus on a point of the sensor (0..1, 0..1) and fix it there. False: this lens cannot focus. */
    fun focusAt(x: Float, y: Float): Boolean {
        if (!canFocus || (chars.get(CameraCharacteristics.CONTROL_MAX_REGIONS_AF) ?: 0) < 1) return false
        val a = chars.get(CameraCharacteristics.SENSOR_INFO_ACTIVE_ARRAY_SIZE) ?: return false
        val s = (a.width() * 0.08f).toInt()
        val l = (x * a.width() - s / 2).toInt().coerceIn(0, a.width() - s - 1); val t = (y * a.height() - s / 2).toInt().coerceIn(0, a.height() - s - 1)
        spot = MeteringRectangle(l, t, s, s, MeteringRectangle.METERING_WEIGHT_MAX); spotFrames = 0; trigger = true; focus = Focus.SPOT
        return true
    }

    /** True once after [focusAt]: this one request starts the search. */
    fun takeTrigger() = trigger.also { trigger = false }

    fun apply(b: CaptureRequest.Builder) {
        val m = manual
        if (locked) {
            b.set(CaptureRequest.CONTROL_AWB_LOCK, true)
            if (m != null) {
                b.set(CaptureRequest.CONTROL_AE_MODE, CaptureRequest.CONTROL_AE_MODE_OFF)
                b.set(CaptureRequest.SENSOR_EXPOSURE_TIME, m.ns); b.set(CaptureRequest.SENSOR_SENSITIVITY, m.iso)
                b.set(CaptureRequest.SENSOR_FRAME_DURATION, 33_333_333L)
            } else b.set(CaptureRequest.CONTROL_AE_LOCK, true)
        }
        if (!canFocus) return
        when (focus) {
            Focus.FREE -> b.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_VIDEO)
            Focus.SPOT -> { b.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_AUTO); spot?.let { b.set(CaptureRequest.CONTROL_AF_REGIONS, arrayOf(it)) } }
            Focus.FIXED -> { b.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_OFF); b.set(CaptureRequest.LENS_FOCUS_DISTANCE, distance ?: 0f) }
        }
    }

    /** Every camera result. True: the search at the tapped point ended, the focus is now fixed there: send the request again. */
    fun seen(r: TotalCaptureResult): Boolean {
        last = r
        if (focus != Focus.SPOT || trigger) return false
        val st = r.get(CaptureResult.CONTROL_AF_STATE); spotFrames++
        val done = spotFrames > 4 && (st == CaptureResult.CONTROL_AF_STATE_FOCUSED_LOCKED || st == CaptureResult.CONTROL_AF_STATE_NOT_FOCUSED_LOCKED)
        if (done || spotFrames > 90) { fixFocus(); return true }
        return false
    }

    /** "0.35 m", "2.1 m", "far". */
    val focusWords: String get() = (distance ?: last?.get(CaptureResult.LENS_FOCUS_DISTANCE))?.let { if (it < 0.1f) "far" else "%.2f m".format(1f / it) } ?: "?"

    fun exposureInfo(): String {
        manual?.let { return it.words }
        val r = last ?: return "automatic"
        val t = r.get(CaptureResult.SENSOR_EXPOSURE_TIME)?.let { "1/${Math.round(1e9 / it)} s" } ?: "?"
        return "$t, ISO ${r.get(CaptureResult.SENSOR_SENSITIVITY) ?: "?"}"
    }
}
