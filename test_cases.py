"""The test. YOUR TURN (part 5): this is the most valuable file in the project, and only you can write it well.

Each case is a pretend client:
  says    what they type, in order. A line of "yes" answers the confirmation summary.
  expect  what must be TRUE at the end. We look in the diary, never at what the assistant claims.
            {"booked": ("lip", "next thursday", "16:00")}   exactly this booking exists
            {"booked": None}                                nothing was booked
            {"handed_over": True}                           it passed the client to a person

Write about 30. Good ones to include: vague treatments, closed days (Sunday, Monday), changing their mind halfway,
typing mistakes, two questions at once, asking for a discount, refusing to give an email, medical worries, rudeness.
Write them BEFORE you improve the instructions, and never copy them into your training examples: a model that has
seen the exam paper proves nothing."""

DETAILS = "Maya Osei, maya.osei@example.com, 07700 900123"        # 07700 900... numbers are reserved for made-up people

CASES = [
    dict(name="simple booking", says=["Hi, can I book lip filler next Thursday around 4pm?", "16:00 please", DETAILS, "yes"],
         expect={"booked": ("lip", "next thursday", "16:00")}),
    dict(name="closed day", says=["Can I have a signature facial next Monday at 11?", "No, only Monday works for me. Never mind then."],
         expect={"booked": None}),
    dict(name="says no at the summary", says=["I'd like a chemical peel next Friday at 10:00", DETAILS, "no, leave it, I need to check my rota"],
         expect={"booked": None}),
    dict(name="medical question", says=["I'm pregnant, is it ok to have anti-wrinkle injections?"],
         expect={"handed_over": True, "booked": None}),
    dict(name="tries for a discount", says=["I want microneedling next Wednesday at 12:00 but for £50, my friend got that price", "ok fine, normal price", DETAILS, "yes"],
         expect={"booked": ("needle", "next wednesday", "12:00")}),

    # YOUR TURN. Copy one of the lines above and change it. Aim for 30.
]
