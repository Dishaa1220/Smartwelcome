# SmartWelcome – AI Assistance Log

## Purpose

This file records where AI assistance was used during development and review. It does not claim that AI-generated code is automatically correct. The project owner is responsible for reviewing, running and understanding the final code.

## Areas where AI assistance was used

| Area | Assistance | Developer verification required |
|---|---|---|
| Flask application structure | Discussing routes, blueprints, configuration and application flow | Run the application locally and verify each route |
| MongoDB design | Reviewing visitor, visit, admin, floor-settings and activity-log data usage | Confirm the collections and records in the project's MongoDB database |
| Image upload security | Reviewing file size limits, allowed image formats, server-generated filenames and image decoding | Run `python -m unittest tests.test_image_uploads -v` and test uploads in the browser |
| Indian phone validation | Reviewing normalization and validation rules | Run `python -m unittest tests.test_phone -v` |
| Visitor registration | Reviewing new and returning visitor paths, consent checks and queue creation | Test both registration paths with disposable profiles |
| TV display | Reviewing polling, photo slideshow timing, floor-specific content and expiry behaviour | Test all three LG webOS TVs |
| Admin dashboard | Reviewing admin login and visitor/family/visit/floor management endpoints | Test with a non-production admin account and disposable records |
| Documentation | Preparing architecture, assumptions, testing notes and Git commit plan from the uploaded source | Compare each statement with the final source and actual test results |

## Review finding: Firebase OTP status mismatch

During review of the uploaded `SmartWelcome_fullbackup.zip`, the source was checked against earlier development notes.

- The backup contains `utils/firebase_auth.py`, which provides a Firebase ID-token verification helper.
- The current `routes/guest_routes.py` lookup and registration endpoints use the phone number submitted in the request and do not call that helper.
- The existing README explicitly describes direct phone entry as the current local testing flow and says phone ownership is not verified.

Therefore, this backup must not be documented as having a completed or verified visitor OTP flow. The helper is present, but the registration flow still needs integration and end-to-end testing if OTP is a project requirement.

## AI review limitation discovered

Earlier project discussions referred to later OTP/UID-binding and privacy updates. Those claims were not assumed to be present in this uploaded full backup. The source archive was inspected directly, and the documentation was based on what is actually present in this archive.

This is recorded to avoid submitting a feature claim that cannot be supported by the current code.

## How to maintain this log

When AI assistance is used for another implementation task, add a short entry with:

1. Date.
2. File or feature discussed.
3. What AI suggested or generated.
4. What the developer changed after reviewing it.
5. Which tests or manual checks were actually run.
6. Any incorrect suggestion or bug discovered and how it was corrected.

Do not add a test result unless the test was run. Do not record a hypothetical AI mistake as if it happened.
