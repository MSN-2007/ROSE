package app.rose

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.app.NotificationManager
import android.content.Intent
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.speech.RecognizerIntent
import android.view.Gravity
import android.view.View
import android.view.WindowInsets
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.LinearLayout.LayoutParams
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import com.google.zxing.integration.android.IntentIntegrator

class MainActivity : Activity() {
    private val matchWidth = LayoutParams.MATCH_PARENT
    private val wrap = LayoutParams.WRAP_CONTENT
    private var log: LinearLayout? = null
    private lateinit var scroll: ScrollView
    private lateinit var cards: LinearLayout
    private lateinit var status: TextView
    private lateinit var send: Button
    private lateinit var input: EditText
    private var drawn = emptyList<Any>()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Connection.isPaired(this)) chat() else welcome()
        if (savedInstanceState == null) invited(intent)
    }

    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); invited(intent) }

    override fun onStart() {
        super.onStart()
        Connection.screen = ::draw
        if (log != null) { connect(); draw() }
        getSystemService(NotificationManager::class.java).run { cancel(1); cancel(2) }
    }

    override fun onStop() { Connection.screen = null; super.onStop() }

    private fun connect() { startForegroundService(Intent(this, RoseService::class.java)) }

    // ── Pairing ──────────────────────────────────────────────────────────────

    private fun welcome() {
        log = null
        val code = EditText(this).apply { hint = "Or paste the code as text"; setSingleLine() }
        setContentView(page().apply {
            gravity = Gravity.CENTER
            addView(label("ROSE", 34f, R.color.rose, bold = true))
            addView(label("On your computer, open ROSE, then Settings, then Phones, and choose Connect a phone.", 17f), room(12))
            addView(button("Scan the code", true) { scan() }, room(24))
            addView(code, room(24))
            addView(button("Connect") { accept(code.text.toString()) }, room(8))
        })
    }

    @Suppress("DEPRECATION")    // the result API that replaces it needs AndroidX activities
    private fun scan() = IntentIntegrator(this).setDesiredBarcodeFormats(IntentIntegrator.QR_CODE).setBeepEnabled(false)
        .setPrompt("Point at the code for the ROSE Android app").setOrientationLocked(false).initiateScan()

    /** A link can come from any app or website, so the user confirms before this phone connects anywhere. */
    private fun invited(intent: Intent?) {
        val invitation = intent?.dataString?.let(Invitation::parse) ?: return
        AlertDialog.Builder(this).setTitle("Connect to this computer?").setMessage(invitation.url)
            .setPositiveButton("Connect") { _, _ -> pair(invitation) }.setNegativeButton("Cancel", null).show()
    }

    private fun accept(text: String) = Invitation.parse(text)?.let(::pair) ?: say("That isn't a ROSE code. Use the one for the Android app.")

    private fun pair(invitation: Invitation) {
        say("Connecting…")
        Connection.pair(applicationContext, invitation) { error ->
            if (error != null) say(error)
            else { Connection.close(); chat(); connect(); Connection.open(applicationContext); draw() }
        }
    }

    // ── Chat ─────────────────────────────────────────────────────────────────

    private fun chat() {
        if (Build.VERSION.SDK_INT >= 33) requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        drawn = emptyList()
        status = label("", 14f, R.color.quiet)
        cards = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val list = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        log = list
        scroll = ScrollView(this).apply { addView(list); isFillViewport = true }
        input = EditText(this).apply { hint = "Ask or tell ROSE anything"; maxLines = 5 }
        send = button("Send", true) {
            val text = input.text.toString().trim()
            if (Connection.busy) Connection.stop() else if (text.isNotEmpty()) { input.setText(""); Connection.ask(text) }
        }
        setContentView(page().apply {
            addView(LinearLayout(context).apply {
                gravity = Gravity.CENTER_VERTICAL
                addView(label("ROSE", 22f, R.color.rose, bold = true), LayoutParams(0, wrap, 1f))
                addView(button("Disconnect") { disconnect() })
            })
            addView(status)
            addView(cards)
            addView(scroll, LayoutParams(matchWidth, 0, 1f))
            addView(LinearLayout(context).apply {
                gravity = Gravity.BOTTOM
                addView(input, LayoutParams(0, wrap, 1f))
                addView(button("Speak") { dictate() })
                addView(send)
            })
        })
    }

    private fun draw() {
        val list = log ?: return
        status.text = Connection.status.ifEmpty { if (Connection.busy) "Working on it…" else "Ready" }
        send.text = if (Connection.busy) "Stop" else "Send"
        cards.removeAllViews()
        Connection.approvals.forEach { cards.addView(card(it), room(8)) }
        val now = Connection.messages + listOfNotNull(Connection.draft.takeIf { it.isNotEmpty() }?.let { Message("rose", it) })
        if (now == drawn) return
        drawn = now.toList()
        list.removeAllViews()
        for (m in now) {
            val mine = m.speaker == "user"
            list.addView(label(m.text, 17f).apply {
                setTextIsSelectable(true)
                if (mine) { background = rounded(R.color.raised); pad(14, 10) }
            }, LayoutParams(wrap, wrap).apply { gravity = if (mine) Gravity.END else Gravity.START; topMargin = dp(12); if (mine) leftMargin = dp(48) })
        }
        scroll.post { scroll.fullScroll(View.FOCUS_DOWN) }
    }

    private fun card(a: Approval) = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        background = rounded(R.color.raised); pad(14, 12)
        addView(label("Needs your approval", 14f, R.color.gold))
        addView(label(a.title, 17f, bold = true))
        addView(ScrollView(context).apply { addView(label(a.detail.take(8000), 13f, R.color.quiet).apply { typeface = Typeface.MONOSPACE }) }, LayoutParams(matchWidth, dp(120)))
        addView(LinearLayout(context).apply {
            addView(button("Approve", true) { it.isEnabled = false; Connection.decide(a, true) })
            addView(button("Reject") { it.isEnabled = false; Connection.decide(a, false) })
        })
    }

    private fun disconnect() {
        AlertDialog.Builder(this).setTitle("Disconnect this phone?").setMessage("You will need a new code to connect again.")
            .setPositiveButton("Disconnect") { _, _ -> stopService(Intent(this, RoseService::class.java)); Connection.forget(this); welcome() }
            .setNegativeButton("Cancel", null).show()
    }

    /** The phone's own speech recognition, on the device where the phone supports it. */
    @Suppress("DEPRECATION")
    private fun dictate() {
        val ask = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
        runCatching { startActivityForResult(ask, SPEECH) }.onFailure { say("This phone has no speech recognition.") }
    }

    @Suppress("DEPRECATION")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == SPEECH) {
            val heard = data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull() ?: return
            input.append(if (input.text.isEmpty()) heard else " $heard")
        } else IntentIntegrator.parseActivityResult(requestCode, resultCode, data)?.contents?.let(::accept)
    }

    // ── Pieces ───────────────────────────────────────────────────────────────

    private fun dp(n: Int) = (n * resources.displayMetrics.density).toInt()
    private fun View.pad(x: Int, y: Int) = setPadding(dp(x), dp(y), dp(x), dp(y))
    private fun room(top: Int) = LayoutParams(matchWidth, wrap).apply { topMargin = dp(top) }
    private fun rounded(color: Int) = GradientDrawable().apply { cornerRadius = dp(14).toFloat(); setColor(getColor(color)) }
    private fun say(text: String) = Toast.makeText(this, text, Toast.LENGTH_LONG).show()
    private fun label(value: String, size: Float, color: Int = R.color.text, bold: Boolean = false) = TextView(this).apply {
        text = value; textSize = size; setTextColor(getColor(color)); if (bold) setTypeface(typeface, Typeface.BOLD)
    }
    private fun button(name: String, main: Boolean = false, tap: (View) -> Unit) = Button(this).apply {
        text = name; isAllCaps = false; minHeight = dp(48)
        if (main) { background = rounded(R.color.rose); setTextColor(getColor(R.color.ground)) } else { setBackgroundColor(0); setTextColor(getColor(R.color.text)) }
        setOnClickListener(tap)
    }
    /** Keeps clear of the status bar, the gesture bar and the keyboard. */
    private fun page() = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        pad(18, 12)
        if (Build.VERSION.SDK_INT >= 30) setOnApplyWindowInsetsListener { v, insets ->
            val b = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime())
            v.setPadding(dp(18) + b.left, dp(12) + b.top, dp(18) + b.right, dp(12) + b.bottom)
            WindowInsets.CONSUMED
        } else fitsSystemWindows = true
    }

    private companion object { const val SPEECH = 7 }
}
