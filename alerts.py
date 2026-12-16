from dotenv import load_dotenv
import os
import resend
from resend.exceptions import ResendError

load_dotenv()

RESEND_API_KEY = os.getenv("RESEND_API_KEY")
ALERT_EMAIL = os.getenv("ALERT_EMAIL")
resend.api_key = RESEND_API_KEY


def send_alert(payload):
    params: resend.Emails.SendParams = {
        "from": "Acme <onboarding@resend.dev>",
        "to": [ALERT_EMAIL],
        "subject": f"[{payload['STATUS']}] {payload['monitor_name']}",
        "html": f"<p>Here is the data:</p><pre><code>{payload}</code></pre>",
    }

    try:
        email = resend.Emails.send(params)
        print("Email Sent Successfully!")
    except ResendError as error:
        print(error)

if __name__=="__main__":
    send_alert({"message": "Hi"})