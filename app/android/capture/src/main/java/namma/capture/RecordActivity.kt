package namma.capture

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.SurfaceTexture
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.Handler
import android.os.HandlerThread
import android.os.StatFs
import android.os.SystemClock
import android.os.VibrationEffect
import android.os.Vibrator
import android.speech.tts.TextToSpeech
import android.view.Gravity
import android.view.TextureView
import android.view.Surface
import android.graphics.Matrix
import android.graphics.RectF
import android.view.View
import android.view.WindowManager
import android.widget.CheckBox
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import namma.core.Coach
import namma.core.Guide
import namma.core.Jobs
import namma.core.Pipeline
import namma.core.Quality
import namma.core.Tour
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.Locale

/** Guided recording: checklist -> LOCK on the brightest wall -> record with pass prompts (lap, reverse lap, diagonals, doorway)
 *  and live cues from the gyroscope (turn speed), gravity (aim) and the preview picture (blur, darkness, light changes).
 *  After STOP the video check (core Quality: tracking breaks, blur, blank walls, dark, light jumps, floor, length) says whether
 *  the take is worth the GPU hours, before anything is uploaded. */
class RecordActivity : Activity(), SensorEventListener {
    private lateinit var rig: CameraRig
    private lateinit var texture: TextureView
    private lateinit var passTitle: TextView; private lateinit var timer: TextView; private lateinit var cue: TextView
    private lateinit var tip: TextView; private lateinit var info: TextView
    private lateinit var lockBtn: View; private lateinit var undoBtn: View; private lateinit var recBtn: android.widget.Button; private lateinit var nextBtn: View
    private lateinit var checklist: View
    private var tts: TextToSpeech? = null
    private val coach = Coach()
    private var job = ""; private var dir: File? = null; private var part = 1; private var stopArmed = 0L; private var lastSpace = 0L
    private var startedAt = 0L; private var pass = 0; private var room = 1
    private val passLog = JSONArray()
    private var lastCueAt = 0L
    private val fw = 480; private val fh = 270                                         // preview samples: 1/4 of 1920x1080 (landscape)
    private val frame = Bitmap.createBitmap(fw, fh, Bitmap.Config.ARGB_8888)
    private val px = IntArray(fw * fh)
    private val worker = HandlerThread("check").apply { start() }
    private val work = Handler(worker.looper)
    @Volatile private var busy = false
    private var extractor = Quality.Extractor()
    private val samples = ArrayList<Quality.Sample>()
    @Volatile private var turnSince = 0.0; @Volatile private var elevation = Double.NaN; private var lastGyro = 0L
    @Volatile private var stepsSince = 0.0; private var stepSensor = false; private var totalSteps = 0
    private var camReady = false
    private val roomOf by lazy { intent.getStringExtra(EXTRA_ROOM_OF) }                 // add a room to this tour (14 Dec)
    private val roomName by lazy { intent.getStringExtra(EXTRA_ROOM_NAME) ?: "the building" }
    private val passList get() = if (roomOf != null) Guide.roomPasses else Guide.passes

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        rig = CameraRig(this, Store.prefs(this).getBoolean("small", false)) { m -> runOnUiThread { say(m, speak = false) } }
        tts = TextToSpeech(this) { if (it == TextToSpeech.SUCCESS) tts?.language = Locale.UK }
        build()
        val need = listOfNotNull(Manifest.permission.CAMERA, if (Build.VERSION.SDK_INT >= 29) Manifest.permission.ACTIVITY_RECOGNITION else null)
            .filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (need.isNotEmpty()) requestPermissions(need.toTypedArray(), 1)
    }

    override fun onRequestPermissionsResult(code: Int, perms: Array<out String>, res: IntArray) {
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) openCamera() else { say("The camera permission is needed", false); finish() }
    }

    private fun build() {
        val root = FrameLayout(this).apply { setBackgroundColor(Color.BLACK) }
        val dm = resources.displayMetrics; val sw = maxOf(dm.widthPixels, dm.heightPixels); val sh = minOf(dm.widthPixels, dm.heightPixels)
        val pw = minOf(sw, sh * 16 / 9); val ph = pw * 9 / 16                         // landscape 16:9 preview, centred
        texture = TextureView(this)
        root.addView(texture, FrameLayout.LayoutParams(pw, ph, Gravity.CENTER))
        texture.surfaceTextureListener = object : TextureView.SurfaceTextureListener {
            override fun onSurfaceTextureAvailable(s: SurfaceTexture, a: Int, b: Int) = openCamera()
            override fun onSurfaceTextureSizeChanged(s: SurfaceTexture, a: Int, b: Int) = fitPreview()
            override fun onSurfaceTextureDestroyed(s: SurfaceTexture) = true
            override fun onSurfaceTextureUpdated(s: SurfaceTexture) {}
        }

        texture.setOnTouchListener { v, e ->                                          // after Unlock focus: a tap on the picture focuses there and locks it
            if (e.action == android.view.MotionEvent.ACTION_UP && rig.recording && rig.locked) {
                if (rig.focusFixed) say("Tap Unlock focus first", false, warn = false)
                else if (rig.focusAt(e.x / v.width, e.y / v.height, rotationDeg() == 270)) say("Focusing there…", false, warn = false)
            }
            true
        }
        rig.onFocus = { runOnUiThread { labels(); say("Focus locked at ${rig.focusWords}", false, warn = false) } }
        val top = Ui.column(this, 8).apply { setBackgroundColor(0x99000000.toInt()) }
        passTitle = Ui.text(this, "Before you start", 18f, bold = true); timer = Ui.text(this, "", 14f, Ui.DIM)
        top.addView(passTitle); top.addView(timer)
        root.addView(top, FrameLayout.LayoutParams(sw * 62 / 100, -2, Gravity.TOP or Gravity.START))

        cue = Ui.text(this, "", 22f, Color.WHITE, true).apply {
            gravity = Gravity.CENTER; setBackgroundColor(0xCCE5484D.toInt()); visibility = View.GONE; setPadding(24, 16, 24, 16)
        }
        root.addView(cue, FrameLayout.LayoutParams(sw * 60 / 100, -2, Gravity.CENTER))

        val bottom = Ui.column(this, 8).apply { setBackgroundColor(0x99000000.toInt()) }
        tip = Ui.text(this, Guide.LOCK, 13f); info = Ui.text(this, "", 11f, Ui.DIM)
        bottom.addView(tip); bottom.addView(info)
        root.addView(bottom, FrameLayout.LayoutParams(sw * 70 / 100, -2, Gravity.BOTTOM or Gravity.START))

        val col = Ui.column(this, 8).apply { gravity = Gravity.CENTER }                // buttons on the right, under the thumb
        lockBtn = Ui.button(this, "LOCK", Ui.CARD) { toggleLock() }
        recBtn = Ui.button(this, "●  REC", Ui.WARN) { if (rig.recording) askStop() else startRec() }
        nextBtn = Ui.button(this, "Next ▶", Ui.ACCENT) { nextPass() }
        undoBtn = Ui.button(this, "Undo focus", Ui.CARD) { if (rig.undoFocus()) say("Old focus is back (${rig.focusWords})", false, warn = false); labels() }
        undoBtn.visibility = View.GONE
        for (v in listOf(lockBtn, undoBtn, recBtn, nextBtn)) col.addView(v, LinearLayout.LayoutParams(Ui.dp(this, 120), -2).apply { setMargins(0, 8, 0, 8) })
        root.addView(col, FrameLayout.LayoutParams(-2, -1, Gravity.END))
        recBtn.isEnabled = false; recBtn.alpha = 0.4f; nextBtn.visibility = View.GONE

        checklist = makeChecklist(); root.addView(checklist, FrameLayout.LayoutParams(-1, -1))
        Ui.insets(root, top, bottom, col, checklist)                                   // Android 15+: clear of the bars and the cut-out
        setContentView(root)
    }

    @Suppress("DEPRECATION")
    private fun rotationDeg() = when (windowManager.defaultDisplay.rotation) { Surface.ROTATION_90 -> 90; Surface.ROTATION_180 -> 180; Surface.ROTATION_270 -> 270; else -> 0 }

    /** Camera buffers come in sensor orientation; turn and scale them to fill the landscape view (as Camera2Basic does). */
    private fun fitPreview() {
        val vw = texture.width.toFloat(); val vh = texture.height.toFloat(); if (vw == 0f) return
        val bw = rig.preview.width.toFloat(); val bh = rig.preview.height.toFloat(); val rot = rotationDeg()
        val m = Matrix(); val view = RectF(0f, 0f, vw, vh); val buf = RectF(0f, 0f, bh, bw); val cx = view.centerX(); val cy = view.centerY()
        if (rot == 90 || rot == 270) {
            buf.offset(cx - buf.centerX(), cy - buf.centerY()); m.setRectToRect(view, buf, Matrix.ScaleToFit.FILL)
            val k = maxOf(vh / bh, vw / bw); m.postScale(k, k, cx, cy); m.postRotate((rot - 180).toFloat(), cx, cy)
        } else if (rot == 180) m.postRotate(180f, cx, cy)
        texture.setTransform(m)
    }

    private fun makeChecklist(): View {
        val c = Ui.column(this, 20).apply { setBackgroundColor(Ui.BG) }
        c.addView(Ui.text(this, if (roomOf != null) "Add a room to $roomName" else "Before you film", 24f, bold = true))
        c.addView(Ui.text(this, if (roomOf != null) "Tick each one. Start in the built part, film the new room, end back in the built part."
            else "Tick each one. A room takes about 2 minutes; a whole floor in one take can be 20 minutes.", 14f, Ui.DIM))
        val boxes = (if (roomOf != null) Guide.roomChecklist + Guide.checklist.take(5) else Guide.checklist).map { s -> CheckBox(this).apply { text = s; textSize = 16f; setTextColor(Ui.TEXT); setPadding(8, 16, 8, 16) } }
        boxes.forEach { c.addView(it) }
        c.addView(Ui.wide(Ui.text(this, "While filming the app tells you what to do in every room, and it warns you when you turn too fast, aim straight at " +
            "the floor, the picture blurs, or the light changes. The video is saved on this phone in Movies/NAMMA, a new file about every minute.", 14f, Ui.DIM), this, 12))
        val go = Ui.button(this, "Ready") {
            if (boxes.all { it.isChecked }) { checklist.visibility = View.GONE; passTitle.text = "Lock the camera"; say(Guide.LOCK, speak = true, warn = false) }
            else say("Tick all of them first", false)
        }
        c.addView(Ui.wide(go, this, 20))
        return ScrollView(this).apply { addView(c) }
    }

    private fun openCamera() {
        if (camReady || checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) return
        val st = texture.surfaceTexture ?: return
        camReady = true
        try { rig.open(st) { runOnUiThread {
            rig.hint = (rig.sensorOrientation - rotationDeg() + 360) % 360; fitPreview(); recBtn.isEnabled = true; recBtn.alpha = 1f
            info.text = "${rig.lens} · ${rig.size.width}x${rig.size.height} ${if (rig.hevc) "HEVC" else "H.264"} ${rig.bitrate / 1_000_000} Mbps · 30 fps · stabilisation ${if (rig.stabilised) "on" else "off"} · room for ${minutesLeft()} min"
        } } }
        catch (e: Exception) { camReady = false; say("Camera: ${e.message}", false) }
    }

    /** The first LOCK fixes exposure, white balance and focus together, before or after REC. Once filming with everything locked, the
     *  button frees and fixes the focus only. */
    private fun toggleLock() {
        if (rig.recording && rig.locked) { toggleFocus(); return }
        val pick = rig.lock(!rig.locked); labels()
        if (!rig.locked) { tip.text = Guide.LOCK; return }
        if (!rig.recording) tip.text = "Locked: ${rig.exposureInfo()}${if (pick == null) " (this phone has no manual shutter: exposure locked as is)" else ""}. Go to the entrance, then tap REC."
        pick?.warn?.let { say(it, true) } ?: say(if (rig.recording) "Locked: exposure, colour and focus" else "Locked. Go to the entrance, then tap record.", true, warn = false)
    }

    private fun toggleFocus() {
        val free = rig.focusFixed; rig.focus(free); labels()
        if (free) say("Focus is free. Tap what should be sharp, or go close and tap Lock focus.", false, warn = false) else say("Focus locked at ${rig.focusWords}", false, warn = false)
    }

    private fun labels() {
        (lockBtn as android.widget.Button).text = when { !rig.locked -> "LOCK"; !rig.recording -> "UNLOCK"; rig.focusFixed -> "Unlock focus"; else -> "LOCK FOCUS" }
        undoBtn.visibility = if (rig.recording && rig.canUndo) View.VISIBLE else View.GONE
    }

    private fun startRec() {
        if (minutesLeft() < 3) { say("The phone is almost full: free some space first", false); return }
        val d = Takes.newFolder(this); if (!d.isDirectory) { say("Could not make the folder ${d.path}", false); return }
        job = Jobs.newId(); dir = d; part = 1; stopArmed = 0L
        try {
            rig.start(Takes.PART_BYTES, { i -> Takes.part(d, i) }, onPart = { p -> part = p; Takes.announce(this, listOf(Takes.part(d, p - 1))) },
                onBroken = { why -> if (rig.recording) { stopRec(); say("Recording stopped ($why). Everything so far is saved. Tap REC to go on.", true) } })
        } catch (e: Exception) { say("Could not start recording: ${e.message}", false); rig.stop(); return }
        filming = job                                                              // in the list from the first second: a crash cannot hide it
        Store.add(this, LocalJob(job, defaultName(), d.path, System.currentTimeMillis()).apply {
            upload = "recording"; side = Takes.side(this@RecordActivity).path; if (roomOf != null) { kind = "room"; addTo = roomOf }
        })
        startedAt = SystemClock.elapsedRealtime(); pass = 0; room = 1; lastSpace = 0L; while (passLog.length() > 0) passLog.remove(0)
        synchronized(samples) { samples.clear() }; extractor = Quality.Extractor(); turnSince = 0.0; lastGyro = 0L; stepsSince = 0.0; totalSteps = 0
        recBtn.text = "■  STOP"; labels(); nextBtn.visibility = View.VISIBLE
        showPass(); listen(true); tickUi()
        if (!rig.locked) say("Point at the brightest wall and tap LOCK", true)
    }

    private fun defaultName() = (if (roomOf != null) "New room " else "Room ") + java.text.SimpleDateFormat("d MMM HH:mm", Locale.getDefault()).format(java.util.Date())

    private fun minutesLeft() = Takes.minutesLeft(rig.bitrate)

    /** One accidental tap must not end a 20-minute take: STOP needs a second tap. */
    private fun askStop() {
        if (now() - stopArmed < 4000) { stopRec(); return }
        stopArmed = now(); recBtn.text = "Tap again\nto STOP"
        recBtn.postDelayed({ if (rig.recording && now() - stopArmed >= 4000) recBtn.text = "■  STOP" }, 4100)
    }

    private fun showPass() {
        val p = passList[pass]
        passTitle.text = if (roomOf != null) "New room · ${p.title}" else "Room $room · ${p.title}"
        tip.text = p.tip + "\n" + Guide.rules.joinToString("\n") { "· $it" }
        passLog.put(JSONObject().put("room", room).put("pass", p.title).put("t", (SystemClock.elapsedRealtime() - startedAt) / 1000.0))
        say(p.say, speak = true, warn = false, show = false)
    }

    private fun nextPass() {
        if (pass < passList.size - 1) pass++
        else if (roomOf != null) { say("That was the last step: tap STOP", speak = true, warn = false); return }   // one room per video
        else { room++; pass = 0 }
        showPass()
    }

    private fun tickUi() {
        if (!rig.recording) return
        val s = (SystemClock.elapsedRealtime() - startedAt) / 1000
        timer.text = "REC  %d:%02d   ·   turn %.0f°/s   ·   saved on phone: file %d".format(s / 60, s % 60, coach.turnDegPerS, part)
        if (now() - lastSpace > 10_000) {                                            // never run the phone full: the last file could not be closed
            lastSpace = now(); val left = minutesLeft()
            if (left <= 0) { stopRec(); say("The phone is full. Everything so far is saved.", true); return }
            if (left <= 2) say("Only $left minutes of space left", true)
        }
        if (texture.isAvailable && !busy) {                                          // the preview picture, 4 per second
            texture.getBitmap(frame); frame.getPixels(px, 0, fw, 0, 0, fw, fh); busy = true
            val t = (now() - startedAt) / 1000.0; val turn = turnSince; turnSince = 0.0; val el = elevation
            val st = if (stepSensor) stepsSince.also { stepsSince = 0.0 } else Double.NaN
            val luma = IntArray(fw * fh) { val c = px[it]; ((c shr 16 and 255) * 299 + (c shr 8 and 255) * 587 + (c and 255) * 114) / 1000 }
            work.post {                                                                  // sample + cues off the UI thread
                val smp = extractor.add(t, luma, fw, fh, turn, el, st); synchronized(samples) { samples.add(smp) }
                val c = coach.frame(now(), smp.luma, smp.sharp); busy = false
                if (c != null) runOnUiThread { show(c) }
            }
        }
        if (SystemClock.elapsedRealtime() - lastCueAt > 2500) cue.visibility = View.GONE
        timer.postDelayed({ tickUi() }, 250)
    }

    private fun now() = SystemClock.elapsedRealtime()

    private fun listen(on: Boolean) {
        val sm = getSystemService(SensorManager::class.java)!!
        if (!on) { sm.unregisterListener(this); return }
        sm.getDefaultSensor(Sensor.TYPE_GYROSCOPE)?.let { sm.registerListener(this, it, SensorManager.SENSOR_DELAY_GAME) }
        val stepOk = Build.VERSION.SDK_INT < 29 || checkSelfPermission(Manifest.permission.ACTIVITY_RECOGNITION) == PackageManager.PERMISSION_GRANTED
        stepSensor = stepOk && sm.getDefaultSensor(Sensor.TYPE_STEP_DETECTOR)?.let { sm.registerListener(this, it, SensorManager.SENSOR_DELAY_FASTEST) } == true
        coach.hasSteps = stepSensor
        (sm.getDefaultSensor(Sensor.TYPE_GRAVITY) ?: sm.getDefaultSensor(Sensor.TYPE_ACCELEROMETER))?.let { sm.registerListener(this, it, SensorManager.SENSOR_DELAY_UI) }
    }

    override fun onSensorChanged(e: SensorEvent) {
        if (!rig.recording) return
        val v = e.values
        val c = when (e.sensor.type) {
            Sensor.TYPE_GYROSCOPE -> {
                val t = now(); if (lastGyro > 0) turnSince += Math.toDegrees(Math.sqrt((v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).toDouble())) * (t - lastGyro) / 1000.0
                lastGyro = t; coach.gyro(t, v[0], v[1], v[2])
            }
            Sensor.TYPE_STEP_DETECTOR -> { stepsSince += 1.0; totalSteps++; coach.step(now()); null }
            else -> { elevation = Coach.elevation(v[0], v[1], v[2]); coach.gravity(now(), v[0], v[1], v[2]) }
        }
        c?.let { show(it) }
    }

    override fun onAccuracyChanged(s: Sensor?, a: Int) {}

    private fun show(c: Coach.Cue) = say(c.text, speak = true, warn = true)

    private fun say(text: String, speak: Boolean, warn: Boolean = true, show: Boolean = true) {
        if (show) { cue.text = text; cue.setBackgroundColor(if (warn) 0xCCE5484D.toInt() else 0xCC2BB3A3.toInt()); cue.visibility = View.VISIBLE; lastCueAt = now() }
        if (speak) tts?.speak(text, TextToSpeech.QUEUE_FLUSH, null, "cue")
        if (warn && speak) vibrate()
    }

    private fun vibrate() {
        @Suppress("DEPRECATION") val v = getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator ?: return
        if (Build.VERSION.SDK_INT >= 26) v.vibrate(VibrationEffect.createOneShot(120, VibrationEffect.DEFAULT_AMPLITUDE))
    }

    private fun stopRec() {
        if (!rig.recording) return
        rig.stop(); listen(false); filming = null
        val d = dir ?: return; val id = job; val seconds = (SystemClock.elapsedRealtime() - startedAt) / 1000
        recBtn.text = "●  REC"; labels(); nextBtn.visibility = View.GONE; cue.visibility = View.GONE
        val fs = Takes.files(d); val bytes = fs.sumOf { it.length() }
        Store.update(this, id) { it.upload = "saved"; it.total = bytes }; Takes.announce(this, fs)
        if (bytes < 100_000) { say("The recording is empty, try again", false); Store.remove(this, id); return }
        work.post {                                                                      // after the last sample is in
            val list = synchronized(samples) { ArrayList(samples) }; val q = Quality.score(list, rig.locked)
            Store.all(this).find { it.id == id }?.let { j -> writeMeta(j, seconds, q, list, forced = false) }   // before any question is asked
            runOnUiThread { checked(id, fs.size, bytes, seconds, q) }
        }
    }

    /** The video check's answer, then name + upload (or record again). A bad take is not uploaded unless asked for. The video is
     *  already safe on the phone whatever is tapped here; it can also be uploaded later from the home screen. */
    private fun checked(id: String, files: Int, bytes: Long, seconds: Long, q: Quality.Report) {
        val word = when (q.verdict) { Quality.GOOD -> "Good"; Quality.RISKY -> "Risky"; else -> "Bad" }
        val box = Ui.column(this, 20)
        box.addView(Ui.text(this, "✓ Saved on this phone: Movies/NAMMA/${dir?.name} ($files files, ${bytes shr 20} MB)", 16f, Ui.ACCENT, true))
        box.addView(Ui.text(this, "Video check: $word (${q.score}/100)", 20f, if (q.good) Ui.ACCENT else Ui.WARN, true))
        box.addView(Ui.text(this, when (q.verdict) {
            Quality.GOOD -> "This take should give a good 3D model."
            Quality.RISKY -> "It may work, but parts of the model can come out broken or smeared."
            else -> "This take will most likely give a bad model. Record again instead of spending GPU hours on it."
        }, 15f))
        box.addView(Ui.text(this, q.words(), 14f, Ui.DIM))
        val name = EditText(this).apply { setText(defaultName()); setSelectAllOnFocus(true); setTextColor(Ui.TEXT) }
        box.addView(Ui.text(this, "Name (${seconds / 60} min ${seconds % 60} s)", 14f, Ui.DIM)); box.addView(name)
        val nm = { name.text.toString().ifBlank { "Room" } }
        val d = AlertDialog.Builder(this).setView(ScrollView(this).apply { addView(box) }).setCancelable(false)
        if (q.verdict == Quality.BAD) d.setPositiveButton("Record again") { _, _ -> Store.rename(this, id, nm()); say("The first take is kept. Go back to the entrance and tap REC when ready.", true, warn = false) }
            .setNeutralButton("Upload anyway") { _, _ -> upload(id, nm(), forced = true) }
        else d.setPositiveButton("Upload") { _, _ -> upload(id, nm(), forced = false) }
            .setNeutralButton("Keep on phone, upload later") { _, _ -> Store.rename(this, id, nm()); finish() }
        if (!isFinishing && !isDestroyed) d.show()                      // STOP came from leaving the screen: no window to show it in
    }

    private fun writeMeta(j: LocalJob, seconds: Long, q: Quality.Report, list: List<Quality.Sample>, forced: Boolean) {
        val meta = JSONObject().put("name", j.name).put("preset", Pipeline.PRESET).put("seconds", seconds).put("rooms", room)
            .put("device", "${Build.MANUFACTURER} ${Build.MODEL} (Android ${Build.VERSION.RELEASE})")
            .put("camera", JSONObject().put("lens", rig.lens).put("zoom", rig.zoom.toDouble()).put("width", rig.size.width).put("height", rig.size.height)
                .put("fps", 30).put("bitrate", rig.bitrate).put("codec", if (rig.hevc) "hevc" else "h264").put("locked", rig.locked)
                .put("exposure", rig.exposureInfo()).put("manual_shutter", rig.manual != null).put("stabilisation", if (rig.stabilised) "on" else "off").put("orientation", "landscape"))
            .put("steps", if (stepSensor) totalSteps else null)
            .put("passes", passLog).put("cues", JSONObject(coach.counts.mapKeys { it.key.name }.mapValues { it.value }))
            .put("quality", q.json().put("uploaded_anyway", forced))
            .put("quality_samples", JSONObject().put("columns", JSONArray(Quality.COLUMNS))
                .put("rows", JSONArray(list.map { it.json() })))
        Tour.parse(roomOf)?.let { t -> meta.put("kind", "room").put("space", t.space).put("folder", t.folder).put("building", roomName) }
        j.meta.writeText(meta.toString(1))
    }

    private fun upload(id: String, name: String, forced: Boolean) {
        Store.rename(this, id, name, forced); Store.update(this, id) { it.upload = "waiting" }
        UploadService.start(this); CheckJob.schedule(this)
        say("Saved. Uploading in the background; you can close the app.", true, warn = false)
        texture.postDelayed({ finish() }, 1500)
    }

    override fun onResume() { super.onResume(); if (texture.isAvailable) openCamera() }

    override fun onPause() {
        if (rig.recording) stopRec()                                    // leaving mid-recording: keep what was filmed
        rig.close(); camReady = false                                   // the camera is given back; LOCK again after returning
        (lockBtn as android.widget.Button).text = "LOCK"; recBtn.isEnabled = false; recBtn.alpha = 0.4f
        if (checklist.visibility != View.VISIBLE) tip.text = Guide.LOCK
        super.onPause()
    }

    override fun onDestroy() { listen(false); rig.quit(); tts?.shutdown(); worker.quitSafely(); super.onDestroy() }

    companion object { @Volatile var filming: String? = null; const val EXTRA_ROOM_OF = "room_of"; const val EXTRA_ROOM_NAME = "room_name" }
}
