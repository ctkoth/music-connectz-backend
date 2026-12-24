package net.musicconnectz.app.keyboard

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import net.musicconnectz.app.BuildConfig
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/** What the server answered. `error` is the server's own sentence when it sent one, otherwise a plain one. */
class ApiResult(val code: Int, val body: JSONObject?, val error: String?) {
    val ok: Boolean get() = code in 200..299
}

/**
 * The keyboard's only door to the server. Every call blocks, so callers run it on a background thread. The token is
 * kept encrypted on this phone. Nothing here logs the text being typed or the token.
 */
object KeyboardApi {
    private const val PREFS = "keyconnectz_keyboard_link"
    private const val TOKEN = "token"
    private const val USERNAME = "username"
    private const val TOKEN_HEADER = "X-Keyboard-Token"

    private fun prefs(context: Context): SharedPreferences {
        val master = MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build()
        return EncryptedSharedPreferences.create(
            context,
            PREFS,
            master,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
        )
    }

    fun token(context: Context): String? = prefs(context).getString(TOKEN, null)?.takeIf { it.isNotBlank() }

    fun username(context: Context): String? = prefs(context).getString(USERNAME, null)

    fun save(context: Context, token: String, username: String) {
        prefs(context).edit().putString(TOKEN, token).putString(USERNAME, username).apply()
    }

    fun forget(context: Context) {
        prefs(context).edit().remove(TOKEN).remove(USERNAME).apply()
    }

    fun url(path: String): String = BuildConfig.API_BASE.trimEnd('/') + "/api/economy/" + path

    fun get(path: String, token: String): ApiResult = send("GET", url(path), token, null)

    fun post(path: String, token: String, json: JSONObject): ApiResult = send("POST", url(path), token, json)

    fun delete(path: String, token: String): ApiResult = send("DELETE", url("keyz/keyboard/link/"), token, null)

    /** The one call made without a token: the phone swaps the code the member read off their account for its token. */
    fun link(code: String): ApiResult =
        send("POST", url("keyz/keyboard/link/"), null, JSONObject().put("code", code))

    private fun send(method: String, address: String, token: String?, json: JSONObject?): ApiResult {
        val conn = try {
            URL(address).openConnection() as HttpURLConnection
        } catch (e: Exception) {
            return ApiResult(0, null, "Couldn't reach KeyConnectZ. Check the connection and try again.")
        }
        return try {
            conn.requestMethod = method
            conn.connectTimeout = 15_000
            conn.readTimeout = 90_000
            conn.setRequestProperty("Accept", "application/json")
            if (token != null) conn.setRequestProperty(TOKEN_HEADER, token)
            if (json != null) {
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", "application/json")
                conn.outputStream.use { it.write(json.toString().toByteArray(Charsets.UTF_8)) }
            }
            read(conn)
        } catch (e: Exception) {
            ApiResult(0, null, "Couldn't reach KeyConnectZ. Check the connection and try again.")
        } finally {
            conn.disconnect()
        }
    }

    /** A voice clip, sent as one multipart file. The clip is read from disk as it is sent, never held in memory. */
    fun upload(path: String, token: String, file: File, mime: String): ApiResult {
        val boundary = "KeyConnectZ" + System.currentTimeMillis().toString(16)
        val conn = try {
            URL(url(path)).openConnection() as HttpURLConnection
        } catch (e: Exception) {
            return ApiResult(0, null, "Couldn't send that clip. Check the connection and try again.")
        }
        return try {
            conn.requestMethod = "POST"
            conn.connectTimeout = 15_000
            conn.readTimeout = 120_000
            conn.doOutput = true
            conn.setChunkedStreamingMode(8192)
            conn.setRequestProperty("Accept", "application/json")
            conn.setRequestProperty(TOKEN_HEADER, token)
            conn.setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
            conn.outputStream.use { out ->
                val head = "--$boundary\r\n" +
                    "Content-Disposition: form-data; name=\"clip\"; filename=\"clip.m4a\"\r\n" +
                    "Content-Type: $mime\r\n\r\n"
                out.write(head.toByteArray(Charsets.UTF_8))
                file.inputStream().use { it.copyTo(out) }
                out.write("\r\n--$boundary--\r\n".toByteArray(Charsets.UTF_8))
            }
            read(conn)
        } catch (e: Exception) {
            ApiResult(0, null, "Couldn't send that clip. Check the connection and try again.")
        } finally {
            conn.disconnect()
        }
    }

    private fun read(conn: HttpURLConnection): ApiResult {
        val code = conn.responseCode
        val stream = if (code in 200..299) conn.inputStream else conn.errorStream
        val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
        val body = try {
            JSONObject(text)
        } catch (e: Exception) {
            null
        }
        if (code in 200..299) return ApiResult(code, body, null)
        val detail = body?.optString("detail").orEmpty()
        val error = when {
            detail.isNotBlank() -> detail
            code == 401 -> "This phone needs linking again."
            else -> "KeyConnectZ answered $code. Try again."
        }
        return ApiResult(code, body, error)
    }
}
