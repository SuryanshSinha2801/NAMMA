package namma.capture

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.SurfaceTexture
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.hardware.camera2.CaptureResult
import android.hardware.camera2.TotalCaptureResult
import android.media.MediaCodec
import android.media.MediaCodecList
import android.media.MediaFormat
import android.hardware.camera2.CameraMetadata
import namma.core.Exposure
import android.media.MediaRecorder
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.util.Range
import android.util.Size
import android.view.Surface
import java.io.File
import kotlin.math.atan

/** Camera2 + MediaRecorder with the capture rules built in: widest back lens (0.5x / 0.6x), 4K (1080p if asked) at a fixed
 *  30 fps, HEVC at the encoder's top bitrate, video stabilisation (EIS) off, no HDR, landscape; after LOCK: a
 *  flicker-free shutter (1/100 s on 50 Hz mains, ISO to match: Exposure.kt), white balance and focus fixed for the whole video. */
class CameraRig(private val ctx: Context, private val small: Boolean, private val onInfo: (String) -> Unit) {
    private val mgr = ctx.getSystemService(CameraManager::class.java)!!
    private val thread = HandlerThread("camera").apply { start() }
    private val handler = Handler(thread.looper)
    private var device: CameraDevice? = null
    private var session: CameraCaptureSession? = null
    private var previewSurface: Surface? = null
    private val recSurface: Surface = MediaCodec.createPersistentInputSurface()
    private var recorder: MediaRecorder? = null
    @Volatile private var lens0: Lens? = null                                        // exposure, white balance, focus

    lateinit var id: String; private set
    lateinit var chars: CameraCharacteristics; private set
    var zoom = 1f; private set
    var size = Size(1920, 1080); private set
    var fovDeg = 0.0; private set
    val locked get() = lens0?.locked == true
    var recording = false; private set
    var bitrate = 24_000_000; private set
    var hevc = false; private set
    var hint = 0                                                                     // orientation hint, set by the screen
    val manual get() = lens0?.manual
    val preview = Size(1920, 1080)
    var lens = ""; private set
    @Volatile var stabilised = false; private set                                    // what the capture request really asks for

    /** Widest back lens: a logical camera whose zoom goes below 1x (the ultra-wide behind it), else the back camera with the
     *  shortest focal length for its sensor width. */
    fun pick() {
        data class C(val id: String, val ch: CameraCharacteristics, val zoom: Float, val fov: Double)
        val back = mgr.cameraIdList.map { it to mgr.getCameraCharacteristics(it) }
            .filter { it.second.get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_BACK }
        require(back.isNotEmpty()) { "no back camera" }
        val c = back.map { (i, ch) ->
            val z = if (Build.VERSION.SDK_INT >= 30) ch.get(CameraCharacteristics.CONTROL_ZOOM_RATIO_RANGE)?.lower ?: 1f else 1f
            val w = ch.get(CameraCharacteristics.SENSOR_INFO_PHYSICAL_SIZE)?.width ?: 5f
            val f = ch.get(CameraCharacteristics.LENS_INFO_AVAILABLE_FOCAL_LENGTHS)?.minOrNull() ?: 4f
            C(i, ch, z, Math.toDegrees(2 * atan(w / (2.0 * f))) / z)                 // horizontal FOV of the sensor's long side
        }.maxByOrNull { it.fov }!!
        id = c.id; chars = c.ch; lens0 = Lens(c.ch); zoom = c.zoom; fovDeg = c.fov
        lens = if (zoom < 1f) "ultra-wide (${"%.1f".format(zoom)}x)" else "widest lens (${"%.0f".format(fovDeg)}°)"
        val map = chars.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)!!
        val sizes = map.getOutputSizes(MediaRecorder::class.java).toList()
        size = (if (small) null else sizes.firstOrNull { it.width == 3840 && it.height == 2160 })
            ?: sizes.firstOrNull { it.width == 1920 && it.height == 1080 }
            ?: sizes.filter { it.width * 9 == it.height * 16 && it.width <= 1920 }.maxByOrNull { it.width } ?: sizes.maxByOrNull { it.width * it.height }!!
        // HEVC if an encoder takes this size (half the storage of H.264 at the same quality), at its top bitrate (cap 100 Mbps)
        fun cap(mime: String) = MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.filter { it.isEncoder && mime in it.supportedTypes }
            .mapNotNull { runCatching { it.getCapabilitiesForType(mime).videoCapabilities }.getOrNull() }
            .firstOrNull { it.isSizeSupported(size.width, size.height) }
        val h = cap(MediaFormat.MIMETYPE_VIDEO_HEVC); val a = cap(MediaFormat.MIMETYPE_VIDEO_AVC)
        hevc = h != null
        // 15 Dec: 50 Mbps for 4K, 30 for 1080p (was 100 for both = 15 GB for 20 minutes). Training pictures are 1,440 px wide, so
        // this keeps everything they use, and a 20-minute take is about 7.5 GB: it fits the phone and can be uploaded the same day.
        bitrate = minOf(if (size.width > 1920) 50_000_000 else 30_000_000, (h ?: a)?.bitrateRange?.upper ?: 40_000_000)
    }

    val sensorOrientation get() = chars.get(CameraCharacteristics.SENSOR_ORIENTATION) ?: 90

    @SuppressLint("MissingPermission")
    fun open(texture: SurfaceTexture, ready: () -> Unit) {
        pick()
        mgr.openCamera(id, object : CameraDevice.StateCallback() {
            override fun onOpened(d: CameraDevice) { device = d; startSession(texture, ready) }
            override fun onDisconnected(d: CameraDevice) { d.close(); device = null }
            override fun onError(d: CameraDevice, e: Int) { d.close(); device = null; onInfo("Camera error $e: close other camera apps and try again") }
        }, handler)
    }

    @Suppress("DEPRECATION")
    private fun startSession(texture: SurfaceTexture, ready: () -> Unit) {
        recorder(File(ctx.cacheDir, "probe.mp4")).apply { prepare(); release() }             // sizes the persistent surface
        texture.setDefaultBufferSize(preview.width, preview.height); val p = Surface(texture); previewSurface = p
        device!!.createCaptureSession(listOf(p, recSurface), object : CameraCaptureSession.StateCallback() {
            override fun onConfigured(s: CameraCaptureSession) { session = s; repeat(); ready() }
            override fun onConfigureFailed(s: CameraCaptureSession) { onInfo("This phone refused the camera setup") }
        }, handler)
    }

    private fun request(trigger: Boolean = false): CaptureRequest {
        val b = device!!.createCaptureRequest(CameraDevice.TEMPLATE_RECORD)
        b.addTarget(previewSurface!!); if (recording) b.addTarget(recSurface)
        b.set(CaptureRequest.CONTROL_MODE, CaptureRequest.CONTROL_MODE_AUTO)
        val fps = chars.get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES)?.firstOrNull { it.lower == 30 && it.upper == 30 }
        b.set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, fps ?: Range(15, 30))
        // off (15 Dec, the capture guide's rule): it warps every frame differently, which hurts the camera solve
        b.set(CaptureRequest.CONTROL_VIDEO_STABILIZATION_MODE, CaptureRequest.CONTROL_VIDEO_STABILIZATION_MODE_OFF)
        stabilised = false
        b.set(CaptureRequest.CONTROL_SCENE_MODE, CaptureRequest.CONTROL_SCENE_MODE_DISABLED)            // no HDR scene mode
        if (Build.VERSION.SDK_INT >= 30 && zoom != 1f) b.set(CaptureRequest.CONTROL_ZOOM_RATIO, zoom)
        lens0?.apply(b)
        if (trigger) b.set(CaptureRequest.CONTROL_AF_TRIGGER, CaptureRequest.CONTROL_AF_TRIGGER_START)
        return b.build()
    }

    private fun repeat() {
        val cb = object : CameraCaptureSession.CaptureCallback() {
            override fun onCaptureCompleted(s: CameraCaptureSession, r: CaptureRequest, result: TotalCaptureResult) {
                if (lens0?.seen(result) == true) { repeat(); onFocus?.invoke() }
            }
        }
        try {
            session?.setRepeatingRequest(request(), cb, handler)
            if (lens0?.takeTrigger() == true) session?.capture(request(trigger = true), cb, handler)
        } catch (e: Exception) { onInfo("Camera: ${e.message}") }
    }

    /** Called (camera thread) when a tapped point is in focus and fixed. */
    @Volatile var onFocus: (() -> Unit)? = null

    /** Fix exposure, white balance and focus as they are now (the user points at the brightest wall first). */
    fun lock(on: Boolean): Exposure.Pick? { val p = lens0?.lock(on); handler.post { repeat() }; return p }

    /** Focus only, also while filming: free it, or fix it where it is now. */
    fun focus(free: Boolean) { lens0?.let { if (free) it.freeFocus() else it.fixFocus() }; handler.post { repeat() } }

    /** Focus on a point of the landscape picture (0..1) and fix it there. flipped: the phone is held the other way up. */
    fun focusAt(u: Float, v: Float, flipped: Boolean): Boolean {
        val a = chars.get(CameraCharacteristics.SENSOR_INFO_ACTIVE_ARRAY_SIZE) ?: return false
        val c = (9f / 16f) / (a.height().toFloat() / a.width()); val x = if (flipped) 1 - u else u; val y = if (flipped) 1 - v else v
        val ok = lens0?.focusAt(x, (1 - c) / 2 + y * c) == true; if (ok) handler.post { repeat() }
        return ok
    }

    fun undoFocus(): Boolean { val ok = lens0?.undoFocus() == true; if (ok) handler.post { repeat() }; return ok }
    val canUndo get() = lens0?.before != null
    val focusFixed get() = lens0?.focus == Lens.Focus.FIXED
    val focusWords get() = lens0?.focusWords ?: "?"
    fun exposureInfo(): String = lens0?.exposureInfo() ?: ""

    private fun recorder(file: File): MediaRecorder {
        val m = if (Build.VERSION.SDK_INT >= 31) MediaRecorder(ctx) else @Suppress("DEPRECATION") MediaRecorder()
        m.setVideoSource(MediaRecorder.VideoSource.SURFACE)
        m.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
        m.setOutputFile(file.path)
        m.setVideoEncodingBitRate(bitrate); m.setVideoFrameRate(30); m.setVideoSize(size.width, size.height)
        m.setVideoEncoder(if (hevc) MediaRecorder.VideoEncoder.HEVC else MediaRecorder.VideoEncoder.H264)
        m.setOrientationHint(hint)                                                // landscape (the screen sets it from its rotation)
        m.setInputSurface(recSurface)
        return m
    }

    /** The take is written as a row of short files: when one reaches partBytes the recorder goes on in the next without a pause
     *  (setNextOutputFile). Every finished file plays on its own, so a crash or a dead battery costs at most the last one, and the
     *  4 GB limit of a single MP4 (about 11 minutes here) never applies. next(i) names file i; onPart: a file was finished. */
    fun start(partBytes: Long, next: (Int) -> File, onPart: (Int) -> Unit, onBroken: (String) -> Unit) {
        val r = recorder(next(1)); roll(r, partBytes, next, onPart, onBroken)
        r.prepare(); r.start(); recorder = r; recording = true; handler.post { repeat() }
    }

    fun stop() {
        if (!recording) return
        recording = false; handler.post { repeat() }
        try { recorder?.stop() } catch (e: RuntimeException) { onInfo("The recording was too short") }
        recorder?.release(); recorder = null
    }

    fun close() {
        stop(); lens0?.lock(false); session?.close(); session = null; device?.close(); device = null; previewSurface?.release(); previewSurface = null
    }

    fun quit() { close(); recSurface.release(); thread.quitSafely() }
}

/** Let a recorder go on in the next file whenever one is full (before prepare()). */
internal fun roll(r: MediaRecorder, partBytes: Long, next: (Int) -> File, onPart: (Int) -> Unit, onBroken: (String) -> Unit) {
    var part = 1; r.setMaxFileSize(partBytes)
    r.setOnInfoListener { m, what, _ ->
        when (what) {
            MediaRecorder.MEDIA_RECORDER_INFO_MAX_FILESIZE_APPROACHING ->
                try { m.setNextOutputFile(next(part + 1)) } catch (e: Exception) { android.util.Log.e("NammaRec", "next file", e) }
            MediaRecorder.MEDIA_RECORDER_INFO_NEXT_OUTPUT_FILE_STARTED -> { part++; onPart(part) }
            MediaRecorder.MEDIA_RECORDER_INFO_MAX_FILESIZE_REACHED -> onBroken("the recorder could not open the next file")
        }
    }
    r.setOnErrorListener { _, what, extra -> onBroken("recorder error $what/$extra") }
}
