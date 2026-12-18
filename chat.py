"""Talk to your assistant.   python chat.py          see only what a client would see
                          python chat.py --show   also see what the model asks for, and what the code allows
                          add --claude or --llama to talk to Claude, or to the GGUF copy (see assistant.pick_model)

Start with --show. Watching the two sides is the quickest way to understand how this works."""
import sys, time
from assistant import Conversation, pick_model
from clinic import Clinic
from transcripts import to_text

GREY, END = "\033[90m", "\033[0m"
show = (lambda line: print(GREY + "   " + line.replace("\n", "\n   ") + END)) if "--show" in sys.argv else (lambda line: None)

def confirm(summary):
    print("\n   PLEASE CHECK\n   " + summary.replace("\n", "\n   "))
    return input("   Type yes to book, or say what to change: ")

if __name__ == "__main__":
    print("Loading the model...")
    model = pick_model(sys.argv)
    with Clinic() as clinic:
        talk = Conversation(model, clinic, confirm, show)
        print(f"Ready. This is a practice diary, so book anything you like. Press Enter on an empty line to stop.\n")
        try:
            while text := input("You: ").strip():
                began = time.time(); answer = talk.say(text)
                print(f"\nAssistant: {answer}\n"); show(f"({time.time() - began:.1f} seconds)")
                if talk.handed_over is not None: print("(A person takes over from here. This is practice, so nothing is really sent to anyone.)"); break
        except (EOFError, KeyboardInterrupt): print()
    if len(talk.messages) > 1:
        path = f"conversations/{time.strftime('%Y-%m-%d %H.%M.%S')}.txt"
        with open(path, "w", encoding="utf-8") as f: f.write(to_text(talk.messages))
        # Every conversation is kept. The good ones, and the bad ones you correct, become your training data in part 6.
        print(f"Saved to {path}")
