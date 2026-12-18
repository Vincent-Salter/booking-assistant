'use strict';

/* Hollin Skin Clinic is MADE UP, for the booking assistant demo. It is not a real business.
   The treatment ids, prices and opening days match the You Aesthetics starter, so the guide and test cases still apply.
   The server is the single source of truth: the assistant reads this through /api/config. */

module.exports = {
  name: 'Hollin Skin Clinic',
  // The demo runs on a server whose own clock may be UTC, so the clinic's timezone is fixed here.
  timezone: 'Europe/London',
  currency: '£',
  slotMinutes: 30,
  monthsAhead: 3,
  // Minutes of notice needed for a same-day booking.
  minNoticeMinutes: 60,
  // 0 = Sunday … 6 = Saturday. null = closed. Times are minutes from midnight.
  hours: {
    0: null,
    1: null,
    2: { open: 10 * 60, close: 19 * 60 },
    3: { open: 10 * 60, close: 19 * 60 },
    4: { open: 10 * 60, close: 20 * 60 },
    5: { open: 10 * 60, close: 19 * 60 },
    6: { open: 9 * 60, close: 17 * 60 },
  },
  categories: ['Consultations', 'Injectables', 'Skin', 'Laser'],
  services: [
    { id: 'consult', cat: 'Consultations', name: 'Skin & aesthetics consultation', desc: 'A full assessment and a treatment plan. No obligation to book anything.', mins: 30, price: 0 },
    { id: 'review', cat: 'Consultations', name: 'Follow-up review', desc: 'A check two weeks after an injectable treatment.', mins: 15, price: 0 },
    { id: 'aw1', cat: 'Injectables', name: 'Anti-wrinkle, one area', desc: 'Softens forehead lines, frown lines or crow’s feet.', mins: 30, price: 180 },
    { id: 'aw3', cat: 'Injectables', name: 'Anti-wrinkle, three areas', desc: 'Forehead, frown and eyes treated together.', mins: 45, price: 280 },
    { id: 'lip', cat: 'Injectables', name: 'Lip filler', desc: 'Shape and hydration with hyaluronic acid filler, 0.5 to 1 ml.', mins: 45, price: 250 },
    { id: 'booster', cat: 'Injectables', name: 'Skin booster', desc: 'Injectable hyaluronic acid for deep hydration and glow.', mins: 45, price: 220 },
    { id: 'facial', cat: 'Skin', name: 'Signature facial', desc: 'Deep cleanse, exfoliation, extraction and LED light.', mins: 60, price: 95 },
    { id: 'peel', cat: 'Skin', name: 'Chemical peel', desc: 'Resurfacing for tone, texture and breakouts.', mins: 45, price: 110 },
    { id: 'needle', cat: 'Skin', name: 'Microneedling', desc: 'Collagen induction for scarring, pores and fine lines.', mins: 60, price: 160 },
    { id: 'lhr-s', cat: 'Laser', name: 'Laser hair removal, small area', desc: 'Upper lip, chin or underarms.', mins: 20, price: 45 },
    { id: 'lhr-l', cat: 'Laser', name: 'Laser hair removal, large area', desc: 'Full legs, back or chest.', mins: 60, price: 140 },
  ],
};
