"""Settings. This is the first file to experiment with. Look for YOUR TURN."""

# WHICH MODEL. The folder you downloaded it into (see GUIDE.md, part 1).
# YOUR TURN (part 5): download the smaller 1.7B model too, change this line, and run check.py on both.
MODEL = "models/qwen3-4b"

# YOUR TUNED VERSION. None means "the model exactly as downloaded".
# YOUR TURN (part 6): after tuning, change this to "adapter". Change it back to None and the original returns.
ADAPTER = None

# HOW RANDOM THE ANSWERS ARE. 0 always takes the likeliest next word, so runs are repeatable.
# YOUR TURN: try 0.7 and have the same conversation three times. Would you want that when money is involved?
TEMPERATURE = 0.0

# LONGEST REPLY, in tokens (about 3/4 of a word each). Stops a model that rambles.
MAX_REPLY_TOKENS = 300

# HOW MANY TOOLS the model may use before it must answer the client. Stops it going round in circles.
MAX_STEPS = 5

# HOW MANY TOOLS in a single reply. A confused model can ask for the same thing over and over in one go.
MAX_CALLS_PER_REPLY = 3

# WHERE THE BOOKING RULES LIVE. We start this clinic server with a separate practice diary.
CLINIC_FOLDER = "clinic_server"        # Hollin Skin Clinic: made up, for the demo
PRACTICE_PORT = 5051
