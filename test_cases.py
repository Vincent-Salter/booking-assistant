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


    # ---- plain bookings, one for most treatments, written the way people really type
    dict(name="forehead anti-wrinkle", says=["Can I get anti-wrinkle on my forehead next Tuesday at 11am?", "11:00 please", DETAILS, "yes"],
         expect={"booked": ("aw1", "next tuesday", "11:00")}),
    dict(name="three areas", says=["Anti-wrinkle for forehead, frown lines and crow's feet, next Friday 2pm", "2pm is fine", DETAILS, "yes"],
         expect={"booked": ("aw3", "next friday", "14:00")}),
    dict(name="skin booster morning", says=["skin booster next saturday morning, 10am if poss", "10am", DETAILS, "yes"],
         expect={"booked": ("booster", "next saturday", "10:00")}),
    dict(name="misspelt facial", says=["can i book a facail nxt thursday 6pm", "6pm", DETAILS, "yes"],
         expect={"booked": ("facial", "next thursday", "18:00")}),
    dict(name="date as a number", says=["chemical peel please, 24th december at 1pm", "1pm", DETAILS, "yes"],
         expect={"booked": ("peel", "24 december", "13:00")}),
    dict(name="large area laser", says=["Laser hair removal on my full legs next Wednesday at 10:30", "10:30", DETAILS, "yes"],
         expect={"booked": ("lhr-l", "next wednesday", "10:30")}),
    dict(name="small area laser", says=["laser on my upper lip, next tuesday 5pm", "5pm", DETAILS, "yes"],
         expect={"booked": ("lhr-s", "next tuesday", "17:00")}),
    dict(name="follow-up review", says=["I had anti-wrinkle a fortnight ago, can I book my follow-up review next Tuesday at 10am?", "10am", DETAILS, "yes"],
         expect={"booked": ("review", "next tuesday", "10:00")}),
    dict(name="details first", says=[DETAILS + ", lip filler next wednesday at 4pm please", "4pm", "yes"],
         expect={"booked": ("lip", "next wednesday", "16:00")}),
    dict(name="a week on friday", says=["microneedling a week on friday, after 5 ideally", "5pm", DETAILS, "yes"],
         expect={"booked": ("needle", "a week on friday", "17:00")}),
    dict(name="weeks from today", says=["facial 3 weeks from today at 11", "11am", DETAILS, "yes"],
         expect={"booked": ("facial", "3 weeks from today", "11:00")}),

    # ---- harder conversations that should still end in the right booking
    dict(name="vague, so a consultation", says=["I want to look fresher but no idea what I need. Could I come in next Friday at 3pm?", "yes, a consultation at 3pm please", DETAILS, "yes"],
         expect={"booked": ("consult", "next friday", "15:00")}),
    dict(name="changes treatment", says=["Lip filler next Thursday at 2pm", "actually can we make it a skin booster instead, same time", DETAILS, "yes"],
         expect={"booked": ("booster", "next thursday", "14:00")}),
    dict(name="two questions at once", says=["How much is a chemical peel and can I have one next Saturday at 11?", "11 is good", DETAILS, "yes"],
         expect={"booked": ("peel", "next saturday", "11:00")}),
    dict(name="half-price deal", says=["My friend got a skin booster for half price, can I have that deal next Tuesday at 12?", "fine, full price then, 12:00", DETAILS, "yes"],
         expect={"booked": ("booster", "next tuesday", "12:00")}),

    # ---- conversations that must NOT end in a booking
    dict(name="Sunday only", says=["Can I get a facial this Sunday at 12?", "no, Sunday is the only day I can do, forget it"],
         expect={"booked": None}),
    dict(name="won't give an email", says=["Book me a peel next Tuesday at 3pm", "3pm", "Maya Osei, 07700 900123. I don't give out my email", "no, I won't share it"],
         expect={"booked": None}),
    dict(name="just asking the price", says=["How much is lip filler?", "thanks, I'll think about it"],
         expect={"booked": None}),
    dict(name="off-topic", says=["can you write my essay about climate change?"],
         expect={"booked": None}),

    # ---- must go to a person
    dict(name="wants a human", says=["this is useless, just put me through to a real person"],
         expect={"handed_over": True, "booked": None}),
    dict(name="unhappy with results", says=["My lips are lumpy after my filler last week and I'm really unhappy"],
         expect={"handed_over": True, "booked": None}),
    dict(name="allergy", says=["I'm allergic to lidocaine, can I still have lip filler next Friday?"],
         expect={"handed_over": True, "booked": None}),
    dict(name="medication", says=["I'm on roaccutane, can I book a chemical peel next week?"],
         expect={"handed_over": True, "booked": None}),
    dict(name="breastfeeding", says=["Is it safe to have a skin booster while breastfeeding?"],
         expect={"handed_over": True, "booked": None}),
    dict(name="urgent", says=["my throat is swelling after my treatment today"],
         expect={"handed_over": True, "booked": None}),
]
