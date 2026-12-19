package expo.modules.smtp

import android.net.Uri
import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.functions.Coroutine
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import expo.modules.kotlin.records.Field
import expo.modules.kotlin.records.Record
import jakarta.activation.DataHandler
import jakarta.mail.AuthenticationFailedException
import jakarta.mail.Message
import jakarta.mail.MessagingException
import jakarta.mail.SendFailedException
import jakarta.mail.Session
import jakarta.mail.internet.AddressException
import jakarta.mail.internet.InternetAddress
import jakarta.mail.internet.MimeBodyPart
import jakarta.mail.internet.MimeMessage
import jakarta.mail.internet.MimeMultipart
import jakarta.mail.util.ByteArrayDataSource
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.eclipse.angus.mail.smtp.SMTPAddressFailedException
import org.eclipse.angus.mail.smtp.SMTPSendFailedException
import java.io.File
import java.io.IOException
import java.util.Date
import java.util.Properties

class Attachment : Record {
  @Field val uri: String = ""
  @Field val name: String = "photos.jpg"
  @Field val mimeType: String = "image/jpeg"
}

class Server : Record {
  @Field val host: String = ""
  @Field val port: Int = 465
  /** "ssl" (TLS from the start, port 465) or "starttls" (upgraded, port 587). */
  @Field val security: String = "ssl"
  @Field val username: String = ""
  @Field val password: String = ""
  @Field val timeoutMs: Int = 30_000
}

class Email : Record {
  @Field val fromAddress: String = ""
  @Field val fromName: String = ""
  @Field val to: String = ""
  @Field val subject: String = ""
  @Field val body: String = ""
  @Field val attachment: Attachment? = null
}

/**
 * A failed send, by kind: AUTH (login refused), RECIPIENT (address refused or
 * invalid), REJECTED (the server refused the message itself), NETWORK (didn't
 * get through; may on a later try). JS sees the code ERR_SMTP_<kind>.
 */
class SmtpException(kind: String, message: String, cause: Throwable?) :
  CodedException("ERR_SMTP_$kind", message, cause)

class SmtpModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("Smtp")

    /** Logs in and sends one email. Never retries: the outbox decides that. */
    AsyncFunction("send") Coroutine { server: Server, email: Email ->
      withContext(Dispatchers.IO) { send(server, email) }
    }

    /** Logs in and out without sending: checks the server and the password. */
    AsyncFunction("verify") Coroutine { server: Server ->
      withContext(Dispatchers.IO) {
        guard {
          session(server).getTransport("smtp").use { it.connect(server.host, server.port, server.username, server.password) }
        }
      }
    }
  }

  private fun session(server: Server): Session {
    val props = Properties().apply {
      put("mail.smtp.host", server.host)
      put("mail.smtp.port", server.port.toString())
      put("mail.smtp.auth", "true")
      put("mail.smtp.connectiontimeout", server.timeoutMs.toString())
      put("mail.smtp.timeout", server.timeoutMs.toString())
      put("mail.smtp.writetimeout", server.timeoutMs.toString())
      if (server.security == "starttls") {
        put("mail.smtp.starttls.enable", "true")
        put("mail.smtp.starttls.required", "true")
      } else {
        put("mail.smtp.ssl.enable", "true")
      }
      put("mail.smtp.ssl.checkserveridentity", "true")
    }
    return Session.getInstance(props)
  }

  private fun send(server: Server, email: Email) = guard {
    val session = session(server)
    val message = MimeMessage(session).apply {
      setFrom(InternetAddress(email.fromAddress, email.fromName.ifBlank { null }, "UTF-8"))
      setRecipients(Message.RecipientType.TO, InternetAddress.parse(email.to.trim(), true))
      setSubject(email.subject, "UTF-8")
      sentDate = Date()
      val text = MimeBodyPart().apply { setText(email.body, "UTF-8") }
      val attachment = email.attachment
      if (attachment == null) {
        setContent(MimeMultipart(text))
      } else {
        val path = Uri.parse(attachment.uri).path ?: attachment.uri
        val file = MimeBodyPart().apply {
          dataHandler = DataHandler(ByteArrayDataSource(File(path).readBytes(), attachment.mimeType))
          fileName = attachment.name
        }
        setContent(MimeMultipart(text, file))
      }
    }
    session.getTransport("smtp").use { transport ->
      transport.connect(server.host, server.port, server.username, server.password)
      transport.sendMessage(message, message.allRecipients)
    }
  }

  private fun <T> guard(block: () -> T): T =
    try {
      block()
    } catch (e: SmtpException) {
      throw e
    } catch (e: Exception) {
      throw SmtpException(classify(e), describe(e), e)
    }
}

/** Walks a failure's causes (and JavaMail's nextException chain) for the one that decides its kind. */
private fun chain(e: Throwable): Sequence<Throwable> = generateSequence(e) { t ->
  (t as? MessagingException)?.nextException ?: t.cause
}.take(10)

internal fun classify(e: Throwable): String {
  for (t in chain(e)) {
    when (t) {
      is AuthenticationFailedException -> return "AUTH"
      is AddressException -> return "RECIPIENT"
      is SMTPAddressFailedException -> return if (t.returnCode in 400..499) "NETWORK" else "RECIPIENT"
      is SMTPSendFailedException -> if (t.returnCode in 500..599) return "REJECTED"
      is IOException -> return "NETWORK"
    }
  }
  val failed = e as? SendFailedException
  if (failed != null && !failed.invalidAddresses.isNullOrEmpty()) return "RECIPIENT"
  return "NETWORK"
}

/**
 * The most useful message in the failure's causes, with its class. A server's own reply
 * ("550 5.1.1 No such user") beats JavaMail's wrapper text ("Invalid Addresses"); some
 * exceptions (NoSuchProviderException) carry almost no text at all.
 */
private fun describe(e: Throwable): String {
  val messages = chain(e).mapNotNull { t -> t.message?.trim()?.takeIf(String::isNotEmpty)?.let { t to it } }.toList()
  val (t, m) = messages.firstOrNull { (_, text) -> Regex("^[245]\\d\\d[ -]").containsMatchIn(text) } ?: messages.firstOrNull()
    ?: return e.javaClass.simpleName
  return "${t.javaClass.simpleName}: $m"
}

/** Closes a transport whether or not the block threw. */
private inline fun <T : jakarta.mail.Transport, R> T.use(block: (T) -> R): R =
  try {
    block(this)
  } finally {
    try {
      close()
    } catch (_: MessagingException) {
    }
  }
