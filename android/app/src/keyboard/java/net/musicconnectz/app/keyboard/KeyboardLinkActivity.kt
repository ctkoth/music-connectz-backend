package net.musicconnectz.app.keyboard

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Bundle
import android.provider.Settings
import android.text.InputType
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.ContextCompat

/**
 * Links this phone's KeyConnectZ keyboard to the member's account, and asks for the microphone.
 *
 * An input method cannot ask for a permission itself, so speech input needs this screen: the member allows the
 * microphone here, once, and the keyboard's mic key works from then on. Linking swaps the eight-character code the
 * member reads off their KeyConnectZ page for a token kept encrypted on this phone. Removing the phone deletes that
 * token on the server as well as here.
 */
class KeyboardLinkActivity : ComponentActivity() {

    private lateinit var status: TextView
    private lateinit var codeBox: EditText

    private val askMic = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        say(
            if (granted) "Microphone allowed. The keyboard's mic key works now."
            else "Microphone not allowed, so speech input stays off. Typing and translating still work."
        )
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(20), dp(20), dp(20))
        }
        column.addView(TextView(this).apply { text = "Link the KeyConnectZ keyboard"; textSize = 20f })
        column.addView(TextView(this).apply {
            text = "1. On your KeyConnectZ page, choose Link a keyboard, and copy the eight-character code.\n" +
                "2. Type it here and tap Link.\n\n" +
                "The code works once and runs out after ten minutes. The keyboard then signs in as you, for " +
                "translating and voice. It can't reach anything else on your account."
            setPadding(0, dp(8), 0, dp(12))
        })
        codeBox = EditText(this).apply {
            hint = "Code, for example ABCD2345"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS
            isSingleLine = true
        }
        column.addView(codeBox)
        column.addView(button("Link keyboard") { link() })
        column.addView(button("Allow microphone for speech") { askForMic() })
        column.addView(button("Choose KeyConnectZ as my keyboard") { chooseKeyboard() })
        column.addView(button("Open keyboard settings") {
            startActivity(Intent(Settings.ACTION_INPUT_METHOD_SETTINGS))
        })
        column.addView(button("Remove this phone") { unlink() })
        status = TextView(this).apply { setPadding(0, dp(12), 0, 0) }
        column.addView(status)
        setContentView(column)
        refreshStatus()
    }

    private fun link() {
        val code = codeBox.text.toString().trim()
        if (code.isEmpty()) {
            say("Type the code first.")
            return
        }
        say("Linking…")
        Thread {
            val r = KeyboardApi.link(code)
            val body = r.body
            if (r.ok && body != null) {
                KeyboardApi.save(this, body.optString("token"), body.optString("username"))
                runOnUiThread {
                    codeBox.setText("")
                    say("Linked as @${body.optString("username")}. Switch to KeyConnectZ in any app to start.")
                }
            } else {
                runOnUiThread { say(r.error ?: "That didn't link. Try again.") }
            }
        }.start()
    }

    private fun askForMic() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            say("The microphone is already allowed.")
        } else {
            askMic.launch(Manifest.permission.RECORD_AUDIO)
        }
    }

    private fun chooseKeyboard() {
        val manager = getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager
        manager.showInputMethodPicker()
    }

    private fun unlink() {
        Thread {
            val token = KeyboardApi.token(this)
            if (token == null) {
                runOnUiThread { say("This phone isn't linked.") }
                return@Thread
            }
            // Ask the server to drop the token first: forgetting it here alone would leave a live credential behind.
            val r = KeyboardApi.delete("keyz/keyboard/link/", token)
            KeyboardApi.forget(this)
            runOnUiThread {
                say(if (r.ok) "This phone is removed. The keyboard can no longer translate or use voice."
                    else "Removed on this phone. The server said: ${r.error}")
            }
        }.start()
    }

    private fun refreshStatus() {
        Thread {
            val linked = KeyboardApi.token(this) != null
            val name = KeyboardApi.username(this)
            runOnUiThread {
                say(if (linked) "Linked as @$name." else "Not linked yet.")
            }
        }.start()
    }

    private fun say(message: String) {
        status.text = message
    }

    private fun button(label: String, onTap: () -> Unit): Button = Button(this).apply {
        text = label
        isAllCaps = false
        setOnClickListener { onTap() }
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()
}
