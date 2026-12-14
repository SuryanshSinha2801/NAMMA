package namma.capture

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.net.Uri
import android.webkit.PermissionRequest
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.LinearLayout

/** The tour's link check page (link.html, built into every tour since 14 Dec) inside the app: the phone's camera sends a picture
 *  every 0.7 s to the building's location server; "Linked to the building" when 3 of the last 5 are placed within 0.5 m. */
class LinkActivity : Activity() {
    private lateinit var web: WebView
    private var pending: PermissionRequest? = null
    private var picked: ValueCallback<Array<Uri>>? = null                                   // "Use a photo": the page's file input

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(Ui.BG) }
        val bar = Ui.row(this).apply { setPadding(Ui.dp(this@LinkActivity, 8), Ui.dp(this@LinkActivity, 6), Ui.dp(this@LinkActivity, 8), Ui.dp(this@LinkActivity, 6)) }
        bar.addView(Ui.text(this, "Link check. Not ready? The server is still starting: Reload in a minute. \"Not found\": this tour is older than 14 Dec, skip the check.", 12f, Ui.DIM),
            LinearLayout.LayoutParams(0, -2, 1f))
        bar.addView(Ui.button(this, "Reload", Ui.CARD) { web.reload() })
        bar.addView(Ui.gap(this, 0).apply { layoutParams = LinearLayout.LayoutParams(Ui.dp(this@LinkActivity, 6), 1) })
        bar.addView(Ui.button(this, "Done", Ui.ACCENT) { finish() })
        root.addView(bar)
        web = WebView(this).apply {
            setBackgroundColor(Color.BLACK)
            settings.javaScriptEnabled = true; settings.domStorageEnabled = true; settings.mediaPlaybackRequiresUserGesture = false
            webViewClient = WebViewClient()                                                   // stay in the app
            webChromeClient = object : WebChromeClient() {
                override fun onPermissionRequest(r: PermissionRequest) {                     // the page asks for the camera only
                    runOnUiThread {
                        if (PermissionRequest.RESOURCE_VIDEO_CAPTURE !in r.resources) { r.deny(); return@runOnUiThread }
                        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) r.grant(arrayOf(PermissionRequest.RESOURCE_VIDEO_CAPTURE))
                        else { pending = r; requestPermissions(arrayOf(Manifest.permission.CAMERA), 3) }
                    }
                }
                // "Use a photo" (14 Dec): a WebView opens no file picker by itself; without this the button did nothing
                override fun onShowFileChooser(v: WebView, cb: ValueCallback<Array<Uri>>, p: FileChooserParams): Boolean {
                    picked?.onReceiveValue(null); picked = cb
                    return try { startActivityForResult(p.createIntent(), 4); true } catch (e: Exception) { picked = null; false }
                }
            }
        }
        root.addView(web, LinearLayout.LayoutParams(-1, 0, 1f))
        setContentView(FrameLayout(this).apply { addView(root, FrameLayout.LayoutParams(-1, -1, Gravity.TOP)); Ui.insets(this, root) })
        web.loadUrl(intent.getStringExtra(EXTRA_URL) ?: return finish())
    }

    override fun onRequestPermissionsResult(code: Int, perms: Array<out String>, res: IntArray) {
        val r = pending ?: return; pending = null
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) r.grant(arrayOf(PermissionRequest.RESOURCE_VIDEO_CAPTURE)) else r.deny()
    }

    @Deprecated("Activity result for the photo picker")
    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        if (code != 4) { super.onActivityResult(code, result, data); return }
        picked?.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data)); picked = null
    }

    override fun onDestroy() { web.destroy(); super.onDestroy() }

    companion object { const val EXTRA_URL = "url" }
}
