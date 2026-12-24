package app.rose

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.Base64
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager

class NotPaired : IOException("This phone is not paired any more. Scan a new code.")

/** Trusts exactly one public key. ROSE makes its own certificate at home, so no authority can vouch for it. */
class PinnedTrust(private val pin: String) : X509TrustManager {
    override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
        val seen = Base64.getUrlEncoder().withoutPadding()
            .encodeToString(MessageDigest.getInstance("SHA-256").digest(chain.first().publicKey.encoded))
        if (!MessageDigest.isEqual(seen.toByteArray(), pin.toByteArray())) throw CertificateException("This is not the computer you paired with.")
    }
    override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) = throw CertificateException()
    override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
}

/** Talks to ROSE's dashboard server. Uses nothing from Android, so it is tested on its own. */
class RoseClient(private val url: String, pin: String, private val device: String = "") {
    private val http = OkHttpClient.Builder().connectTimeout(10, TimeUnit.SECONDS).pingInterval(30, TimeUnit.SECONDS).apply {
        if (pin.isNotEmpty()) {     // without a pin the address has a normal certificate, checked the normal way
            val trust = PinnedTrust(pin)
            sslSocketFactory(SSLContext.getInstance("TLS").apply { init(null, arrayOf(trust), null) }.socketFactory, trust)
            hostnameVerifier { _, _ -> true }   // the key already proves which computer this is
        }
    }.build()
    @Volatile private var token = ""

    private fun send(path: String, body: JSONObject?): JSONObject {
        val request = Request.Builder().url(url + path).header("Authorization", "Bearer $token")
        if (body != null) request.post(body.toString().toRequestBody("application/json".toMediaType()))
        http.newCall(request.build()).execute().use { return read(it) }
    }

    private fun read(response: Response): JSONObject {
        val data = runCatching { JSONObject(response.body?.string().orEmpty()) }.getOrDefault(JSONObject())
        if (response.code == 401) throw NotPaired()
        if (!response.isSuccessful) throw IOException(data.optString("error").ifEmpty { "ROSE answered with error ${response.code}." })
        return data
    }

    /** Uses up the one-time key and returns the token this phone signs in with from now on. */
    fun pair(key: String): String {
        val data = try { send("/login", JSONObject().put("pin", key)) } catch (e: NotPaired) { throw IOException("That code was used or has expired. Get a new one.") }
        token = data.getString("token")
        return data.getString("device_token")
    }

    fun signIn() { token = send("/api/device-login", JSONObject().put("device_token", device)).getString("token") }

    /** A signed-in call. ROSE forgets sessions when it restarts, so one refusal means signing in again. */
    fun call(path: String, body: JSONObject? = null): JSONObject {
        if (token.isEmpty()) signIn()
        return try { send(path, body) } catch (e: NotPaired) { signIn(); send(path, body) }
    }

    fun ask(text: String) = call("/api/command", JSONObject().put("text", text))
    fun stop() = call("/api/interrupt", JSONObject())
    fun decide(id: String, approve: Boolean) = call("/api/security/${if (approve) "approve" else "reject"}", JSONObject().put("action_id", id))
    fun pending(): JSONArray = call("/api/security/pending").getJSONArray("pending")

    /** Live events. The token is the first message, as the server expects. */
    fun listen(onEvent: (JSONObject) -> Unit, onClosed: () -> Unit): WebSocket {
        if (token.isEmpty()) signIn()
        return http.newWebSocket(Request.Builder().url("$url/ws").build(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) { webSocket.send(JSONObject().put("token", token).toString()) }
            override fun onMessage(webSocket: WebSocket, text: String) { runCatching { JSONObject(text) }.onSuccess(onEvent) }
            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                if (code == 4001) token = ""
                webSocket.close(1000, null)
                onClosed()
            }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) = onClosed()
        })
    }
}
