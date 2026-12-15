package namma.capture

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** A recording on this phone and what became of it. upload: recording (being filmed, or the app died while filming) | saved (on
 *  the phone, not asked to upload) | waiting | sending | sent. stage/link/reason: from status.json.
 *  15 Dec: a take is a folder of short video files in the phone's own Movies/NAMMA (Takes); the app never deletes those. */
class LocalJob(val id: String, var name: String, val video: String, val created: Long) {
    var upload = "waiting"; var sent = 0L; var total = 0L; var error: String? = null
    var stage: String? = null; var link: String? = null; var reason: String? = null; var updated: String? = null
    var kind = "tour"; var addTo: String? = null                     // "room": a room added to the tour at addTo (14 Dec)
    val room get() = kind == "room"

    var side: String? = null                                         // folder of the small files below; null: beside the video (before 15 Dec)
    val file get() = File(video)
    /** Every video file of this take, in filming order. */
    val files get() = if (file.isDirectory) Takes.files(file) else listOf(file).filter { it.exists() }
    private val sideDir get() = side?.let { File(it) } ?: file.parentFile
    val meta get() = File(sideDir, "$id.meta.json")
    val state get() = File(sideDir, "$id.upload.json")

    fun json(): JSONObject = JSONObject().put("id", id).put("name", name).put("video", video).put("created", created).put("upload", upload)
        .put("sent", sent).put("total", total).putOpt("error", error).putOpt("stage", stage).putOpt("link", link).putOpt("reason", reason)
        .putOpt("updated", updated).putOpt("side", side).put("kind", kind).putOpt("addTo", addTo)

    companion object {
        fun from(j: JSONObject) = LocalJob(j.getString("id"), j.getString("name"), j.getString("video"), j.getLong("created")).apply {
            upload = j.optString("upload", "waiting"); sent = j.optLong("sent"); total = j.optLong("total")
            error = j.optString("error").ifEmpty { null }; stage = j.optString("stage").ifEmpty { null }
            link = j.optString("link").ifEmpty { null }; reason = j.optString("reason").ifEmpty { null }; updated = j.optString("updated").ifEmpty { null }
            side = j.optString("side").ifEmpty { null }; kind = j.optString("kind", "tour"); addTo = j.optString("addTo").ifEmpty { null }
        }
    }
}

/** Where takes are saved: Movies/NAMMA/<date-time>/part_01.mp4 ... in the phone's shared storage. They show in Gallery and Files,
 *  stay when the app is removed, and nothing in this app deletes them (owner, 15 Dec: "i dont want to loose the file"). */
object Takes {
    const val PART_BYTES = 400L shl 20                                 // about a minute of 4K at 50 Mbps

    fun root(ctx: Context): File =
        if (android.os.Build.VERSION.SDK_INT >= 30) File(android.os.Environment.getExternalStoragePublicDirectory(android.os.Environment.DIRECTORY_MOVIES), "NAMMA")
        else File(ctx.getExternalFilesDir(android.os.Environment.DIRECTORY_MOVIES) ?: ctx.filesDir, "NAMMA")

    fun side(ctx: Context): File = (ctx.getExternalFilesDir(null) ?: ctx.filesDir).let { File(it, "takes").apply { mkdirs() } }

    fun newFolder(ctx: Context): File = File(root(ctx), java.text.SimpleDateFormat("yyyy-MM-dd_HH-mm-ss", java.util.Locale.US).format(java.util.Date())).apply { mkdirs() }

    /** Minutes of video the free space holds at this bitrate, 1.5 GB kept free. */
    fun minutesLeft(bitrate: Int): Long = try {
        maxOf(0L, (android.os.StatFs(android.os.Environment.getExternalStorageDirectory().path).availableBytes - 1_500_000_000L) * 8 / bitrate / 60)
    } catch (e: Exception) { 999L }

    fun part(dir: File, i: Int) = File(dir, "part_%02d.mp4".format(i))

    /** The files that hold video, in order (the recorder may leave an empty one it never reached). */
    fun files(dir: File) = (dir.listFiles() ?: emptyArray()).filter { it.name.endsWith(".mp4") && it.length() > 0 }.sortedBy { it.name }

    fun seconds(f: File): Double = try {
        val m = android.media.MediaMetadataRetriever()
        try { m.setDataSource(f.path); (m.extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_DURATION) ?: "0").toLong() / 1000.0 } finally { m.release() }
    } catch (e: Exception) { 0.0 }

    /** Show the files in Gallery at once. */
    fun announce(ctx: Context, fs: List<File>) =
        android.media.MediaScannerConnection.scanFile(ctx, fs.map { it.path }.toTypedArray(), null, null)
}

/** jobs.json in the app's private files; every change is written at once (the app can be closed at any moment). */
object Store {
    private fun f(ctx: Context) = File(ctx.filesDir, "jobs.json")

    @Synchronized fun all(ctx: Context): List<LocalJob> {
        val file = f(ctx); if (!file.exists()) return emptyList()
        return try { JSONArray(file.readText()).let { a -> (0 until a.length()).map { LocalJob.from(a.getJSONObject(it)) } } } catch (e: Exception) { emptyList() }
    }

    @Synchronized fun save(ctx: Context, jobs: List<LocalJob>) {
        val a = JSONArray(); jobs.forEach { a.put(it.json()) }
        val tmp = File(f(ctx).path + ".tmp"); tmp.writeText(a.toString()); tmp.renameTo(f(ctx))
    }

    @Synchronized fun add(ctx: Context, j: LocalJob) = save(ctx, all(ctx) + j)

    @Synchronized fun update(ctx: Context, id: String, change: (LocalJob) -> Unit) {
        val jobs = all(ctx); jobs.find { it.id == id }?.let(change); save(ctx, jobs)
    }

    @Synchronized fun remove(ctx: Context, id: String) {
        val jobs = all(ctx); jobs.find { it.id == id }?.let { j -> if (j.side == null) j.file.delete(); j.state.delete(); j.meta.delete() }   // takes in Movies/NAMMA stay
        save(ctx, jobs.filter { it.id != id })
    }

    fun prefs(ctx: Context) = ctx.getSharedPreferences("namma", Context.MODE_PRIVATE)

    fun rename(ctx: Context, id: String, name: String, forced: Boolean = false) {
        update(ctx, id) { it.name = name }
        all(ctx).find { it.id == id }?.takeIf { it.meta.exists() }?.let { j ->
            val m = JSONObject(j.meta.readText()).put("name", name); if (forced) m.optJSONObject("quality")?.put("uploaded_anyway", true); j.meta.writeText(m.toString(1))
        }
    }

    /** Takes left in "recording": the app or the phone died while filming. Every finished file is good; the last one may not be
     *  closed and is then left out of the upload (renamed, not deleted). */
    fun recover(ctx: Context) {
        for (j in all(ctx).filter { it.upload == "recording" && it.id != RecordActivity.filming }) {
            for (f in j.files) if (Takes.seconds(f) <= 0.0) f.renameTo(File(f.path + ".unfinished"))
            val fs = j.files; val sec = fs.sumOf { Takes.seconds(it) }.toLong()
            if (!j.meta.exists()) j.meta.writeText(JSONObject().put("name", j.name).put("preset", namma.core.Pipeline.PRESET).put("seconds", sec).put("interrupted", true).toString(1))
            update(ctx, j.id) { it.upload = "saved"; it.total = fs.sumOf { f -> f.length() }; it.error = "Recording was interrupted: ${sec / 60} min ${sec % 60} s saved" }
            Takes.announce(ctx, fs)
        }
    }
}
