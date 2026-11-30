import imaplib
import email
import re
import time


def get_otp_from_email(
    imap_user: str,
    imap_password: str,
    subject_keyword: str,
    imap_server: str = "imap.gmail.com",
    max_retries: int = 6,
    retry_delay: int = 5,
) -> str | None:
    """
    Reads the latest unread email matching subject_keyword and extracts a 6-digit OTP.

    Marketplace portals (Amazon Vendor Central, Flipkart Seller Hub) send a
    6-digit verification code via email during login. This function connects via
    IMAP, searches for the OTP email, and parses the code from the body.

    Retries up to max_retries times because the email may not arrive instantly
    after the login button is clicked.
    """
    for attempt in range(max_retries):
        try:
            mail = imaplib.IMAP4_SSL(imap_server)
            mail.login(imap_user, imap_password)
            mail.select("inbox")

            _, message_ids = mail.search(None, f'(UNSEEN SUBJECT "{subject_keyword}")')
            ids = message_ids[0].split()

            if not ids:
                print(f"OTP email not found (attempt {attempt + 1}/{max_retries}), retrying...")
                time.sleep(retry_delay)
                continue

            # Use the most recent matching email
            _, msg_data = mail.fetch(ids[-1], "(RFC822)")
            raw_email = msg_data[0][1]
            msg = email.message_from_bytes(raw_email)

            body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain":
                        body = part.get_payload(decode=True).decode("utf-8", errors="ignore")
                        break
            else:
                body = msg.get_payload(decode=True).decode("utf-8", errors="ignore")

            match = re.search(r"\b(\d{6})\b", body)
            if match:
                otp = match.group(1)
                print(f"OTP extracted: {otp}")
                mail.logout()
                return otp

        except Exception as e:
            print(f"Error reading OTP email: {e}")

        time.sleep(retry_delay)

    print("Failed to retrieve OTP after all retries.")
    return None
