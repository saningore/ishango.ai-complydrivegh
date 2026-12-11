# LinkedIn post draft — paste into LinkedIn, then attach images in order

**Suggested image order (4–6 images):**
1. `02-pilot-board.png` — MST Pilot board (best lead image)
2. `03-expiry-calendar.png` — expiry calendar sorted by urgency
3. `04-drivers.png` — driver licence tracking
4. `05-spreadsheet-import.png` — spreadsheet migration
5. `06-admin-console.png` — multi-tenant admin
6. `01-login.png` — optional closer / brand shot

---

Working software is good.
Software you can test, validate, and improve from real feedback is better.

This week in the Data & AI Industry Readiness Programme with [Ishango.ai](https://www.linkedin.com/company/ishango-ai/), we moved deeper into model development, validation, and hyperparameter tuning — and stopped at the Hyperparameter Tuning slide.

What I’m taking away so far:

🔹 Good models start with good data pipelines — source, clean, transform, and serve data with purpose  
🔹 Validation matters as much as training — edge cases are where systems fail users  
🔹 Hyperparameter tuning is not guessing; it is structured experimentation  
🔹 Shipping is a loop: build → test → listen → improve

I’m applying these lessons in public with **ComplyDrive GH** 🇬🇭 — a compliance assistant for Ghana driving schools.

It helps schools track:
• driver licences  
• roadworthy certificates  
• motor insurance renewals  

…with reminders, multi-school tenancy, spreadsheet import, and automated tests.

Community feedback made the product sharper:

🙏 [Vin Patel](https://www.linkedin.com/in/vin-patel/) — you asked which failure worried me most: a missed renewal or a wrong expiry calculation. That pushed me to harden date logic, boundary tests, and catch-up reminders for missed 30/14/7-day windows.

🙏 [Ntsako Mkasi](https://www.linkedin.com/in/ntsako-mkasi/) — you asked which workflow to pilot first. I chose licence + vehicle-document tracking with renewal reminders. Your point about paper/spreadsheet workflows also shaped the import templates and Pilot board.

Screenshots below show the current build in action with seeded demo schools, including MST Driving School.

Stack so far: FastAPI · Python · Docker · SQLAlchemy · automated testing · CI-minded workflows.

Biggest lesson this week:
Reliable systems are not only trained — they are validated, tuned, and improved with people who care enough to comment.

Thank you [Vincent Aduuna Frimpong](https://www.linkedin.com/in/vincent-frimpong/), [Shadrack Darku](https://www.linkedin.com/in/shadrackdarku/), [Solomon Eshun](https://www.linkedin.com/in/solomon-eshun-788568317/), [Oliver Angélil, PhD](https://www.linkedin.com/in/oliver-angelil/), and the Ishango.ai team.

Grateful to the programme supporters: [German Development Cooperation (GIZ)](https://www.linkedin.com/company/german-development-cooperation-giz-/), [Invest for Jobs](https://www.linkedin.com/company/invest-for-jobs-sonderinitiative-gute-beschaeftigung-fuer-sozial-gerechten-wandel/), [GIZ Ghana](https://www.linkedin.com/company/giz-ghana/), and [KfW](https://www.linkedin.com/company/kfw/).

Still learning. Still validating. Still shipping. 💻🚀

#Ishango #DataEngineering #MachineLearning #ModelValidation #HyperparameterTuning #BuildInPublic #FastAPI #Python #Docker #Ghana #ComplyDrive
