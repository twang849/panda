import os
import readline
import sys

from dotenv import load_dotenv
from openai import OpenAI, OpenAIError

load_dotenv()

MODEL = os.environ.get("OPENAI_MODEL", "gpt-6-luna")


def send(client, text, previous_id):
    stream = client.responses.create(
        model=MODEL,
        input=text,
        previous_response_id=previous_id,
        stream=True,
    )
    response_id = previous_id
    for event in stream:
        if event.type == "response.output_text.delta":
            print(event.delta, end="", flush=True)
        elif event.type == "response.completed":
            response_id = event.response.id
        elif event.type == "response.incomplete":
            reason = event.response.incomplete_details.reason
            print(f"\n[reply cut off: {reason}]", end="")
            response_id = event.response.id
        elif event.type == "response.failed":
            raise OpenAIError(event.response.error.message)
    print()
    return response_id


def main():
    try:
        client = OpenAI()
    except OpenAIError:
        sys.exit("OPENAI_API_KEY is not set.")

    print(f"Model: {MODEL}. Type /reset to start over, /exit to quit.")
    previous_id = None

    while True:
        try:
            text = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return

        if not text:
            continue
        if text == "/exit":
            return
        if text == "/reset":
            previous_id = None
            print("Conversation cleared.")
            continue

        try:
            previous_id = send(client, text, previous_id)
        except OpenAIError as error:
            print(f"\nError: {error}", file=sys.stderr)
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()
