package app.rose

import android.content.Context
import android.os.Handler
import android.os.Looper
import okhttp3.WebSocket
import org.json.JSONObject
import java.util.concurrent.Executors

data class Message(val speaker: String, val text: String)
data class Approval(val id: String, val title: String, val detail: String)

/** The one connection the screen and the notification service share. Its state is only touched on the main thread. */
object Connection {
    val messages = mutableListOf<Message>()
    var approvals = listOf<Approval>(); private set
    var status = ""; private set
    var busy = false; private set
    var draft = ""; private set
    var screen: (() -> Unit)? = null                 // redraws the open screen
    var notify: ((id: Int, title: String, text: String) -> Unit)? = null
    var settled: (() -> Unit)? = null

    private val main = Handler(Looper.getMainLooper())
    private val work = Executors.newSingleThreadExecutor()
    private var client: RoseClient? = null
    private var socket: WebSocket? = null
    private var generation = 0
    private var wait = 1000L

    private fun saved(context: Context) = context.getSharedPreferences("pairing", Context.MODE_PRIVATE)
    fun isPaired(context: Context) = saved(context).contains("device")

    fun pair(context: Context, invitation: Invitation, done: (String?) -> Unit) = work.execute {
        val error = runCatching {
            val device = RoseClient(invitation.url, invitation.pin).pair(invitation.key)
            saved(context).edit().putString("url", invitation.url).putString("pin", invitation.pin).putString("device", device).commit()
        }.exceptionOrNull()
        main.post { done(error?.let { it.message ?: "Could not reach ROSE." }) }
    }

    fun forget(context: Context) {
        close()
        saved(context).edit().clear().apply()
        messages.clear(); approvals = emptyList(); draft = ""
    }

    fun open(context: Context) {
        if (client != null || !isPaired(context)) return
        val p = saved(context)
        client = RoseClient(p.getString("url", "")!!, p.getString("pin", "")!!, p.getString("device", "")!!)
        wait = 1000
        connect(++generation)
    }

    fun close() { generation++; socket?.close(1000, null); socket = null; client = null; busy = false }

    private fun show(text: String) { status = text; screen?.invoke() }

    private fun connect(mine: Int) {
        val c = client ?: return
        show("Connecting…")
        work.execute {
            val result = runCatching { c.listen({ e -> main.post { if (mine == generation) handle(e) } }, { main.post { retry(mine) } }) }
            main.post {
                val error = result.exceptionOrNull()
                if (mine != generation) result.getOrNull()?.cancel()
                else if (error is NotPaired) show(error.message!!)
                else if (error != null) retry(mine)
                else socket = result.getOrNull()
            }
        }
    }

    private fun retry(mine: Int) {
        if (mine != generation) return
        val next = ++generation     // late callbacks from the lost connection are ignored
        socket = null; busy = false
        show("Can't reach ROSE. Trying again…")
        main.postDelayed({ if (next == generation) connect(next) }, wait)
        wait = (wait * 2).coerceAtMost(60_000)
    }

    private fun handle(e: JSONObject) {
        when (e.optString("type")) {
            "history" -> {
                wait = 1000; messages.clear(); draft = ""; status = ""
                val items = e.getJSONArray("items")
                for (i in 0 until items.length()) add(items.getJSONObject(i))
                refreshApprovals()
            }
            "log" -> {
                draft = ""; add(e)
                if (e.optString("speaker") == "rose") { busy = false; if (screen == null) notify?.invoke(1, "ROSE", e.optString("text")) }
            }
            "thinking" -> busy = e.optBoolean("on")
            "delta" -> draft = (if (draft.isEmpty()) "" else "$draft ") + e.optString("text")
            "approval" -> refreshApprovals()
        }
        screen?.invoke()
    }

    private fun add(e: JSONObject) {
        if (e.optString("type", "log") == "log" && e.optString("text").isNotEmpty()) messages.add(Message(e.optString("speaker"), e.optString("text")))
        if (messages.size > 300) messages.removeAt(0)
    }

    private fun refreshApprovals() = background { c ->
        val list = c.pending()
        val found = (0 until list.length()).map { list.getJSONObject(it) }.map { a ->
            val diff = a.optJSONObject("preview")?.optString("diff").orEmpty()
            Approval(a.getString("id"), a.optString("description"), diff.ifEmpty { a.optJSONObject("parameters")?.toString(2).orEmpty() })
        }
        main.post {
            val new = found.filter { a -> approvals.none { it.id == a.id } }
            approvals = found
            if (screen == null && new.isNotEmpty()) notify?.invoke(2, "ROSE needs your approval", new.last().title)
            if (found.isEmpty()) settled?.invoke()
            screen?.invoke()
        }
    }

    private fun background(job: (RoseClient) -> Unit) {
        val c = client ?: return
        work.execute { runCatching { job(c) }.onFailure { main.post { show(it.message ?: "Can't reach ROSE.") } } }
    }

    fun ask(text: String) { busy = true; screen?.invoke(); background { it.ask(text) } }
    fun stop() = background { it.stop() }
    fun decide(a: Approval, approve: Boolean) {
        background { c ->
            val r = c.decide(a.id, approve)
            if (!r.optBoolean("ok", true)) main.post { show(r.optString("error")) }
            refreshApprovals()
        }
    }
}
