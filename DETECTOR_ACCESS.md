# Detector access and evidence

Checked against primary sources on **23 September 2026**.

Provenance Lab performs local media inspection and reproducible transformations. Its built-in workflow does not query external detector services, upload to Gemini, or post to TikTok. It does not include an official local SynthID image/video decoder. A local executable adapter connects a detector you separately possess; installing this interface does not supply a detector, its weights, keys, or access rights.

## What can be done locally

- Inspect embedded metadata and C2PA findings with their validation scope.
- Generate controlled derivatives, compare them with the original, and retain file hashes.
- Run an explicitly configured local detector command according to the application's contract.
- Import external evidence bound to the exact asset SHA-256, with its detector identity and result.

Use only a local executable whose behavior you understand. A third-party command can have its own network behavior; the adapter does not make an arbitrary executable an offline detector. Do not configure a cloud-upload wrapper and then describe the experiment as local-only.

An imported or executable-produced result remains attributed to that source. A well-formed evidence record establishes which file the result claims to concern; it does not independently prove that the detector is scientifically valid. Unknown, unavailable, failed, inconclusive, and not tested results must never be presented as “no watermark.” A generic AI-image classifier and a watermark decoder measure different things.

## SynthID access

Google's current AI Content Detection API is in **Private Preview**. Its public documentation describes JPEG, PNG, and WebP analysis and probabilistic detection across Google and third-party generators. It excludes C2PA analysis and provides an access application. The public page does not expose a complete callable endpoint and response contract, and it does not establish video support or a downloadable decoder. The application cannot manufacture access to that service. [Google Cloud documentation](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/ai-content-detection)

Official legacy Vertex references still mention `WatermarkVerificationModel.verify_image` and `watermark_verification_result`. Those pages do not establish that your account can call a supported service today. Google's migration notice states that the `vertexai.vision_models` module is among those removed from SDK releases after 24 June 2026. The product therefore does not claim that installing an old SDK unlocks SynthID verification. [Legacy image API reference](https://docs.cloud.google.com/python/docs/reference/vertexai/latest/vertexai.preview.vision_models.WatermarkVerificationModel), [SDK migration notice](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/deprecations/genai-vertexai-sdk)

Google documents a signed-in Gemini Apps verification workflow for images, videos, and audio. Current limits include one file of **100 MB or less**, with videos **under 90 seconds**. Its SynthID result channel currently recognizes Google AI content. This does not establish that asking a general Gemini API model whether an image looks AI-generated invokes the watermark detector. If you later use Gemini intentionally, retain the explicit detector response and the submitted file's hash as external evidence. This app does not automate that upload. [Gemini verification help](https://support.google.com/gemini/answer/16722517)

The dedicated SynthID Detector portal is described as an early-tester service. Google's public SynthID Text code concerns text, not image/video decoding. No official publicly downloadable image/video decoder was established by the reviewed primary sources. [Google DeepMind SynthID](https://deepmind.google/models/synthid/), [SynthID Text repository](https://github.com/google-deepmind/synthid-text)

Metadata removal and ordinary transcoding do not establish SynthID removal. Detection on a Seedance clip also requires a detector suitable for the actual watermark scheme; the model name alone does not identify that scheme.

## OpenAI image provenance

[OpenAI Verify](https://openai.com/research/verify/) offers a separate external
check for supported OpenAI signals. Use a permitted exact image and retain
the returned wording and access date. In the observation log choose OpenAI
Verify · C2PA or OpenAI Verify · SynthID only if a channel-specific result is
explicit. A combined or ambiguous response should be recorded under its own
scope. No service call is made by this app. See [OpenAI’s provenance overview](https://openai.com/index/advancing-content-provenance/).

## TikTok labels

TikTok's approved Research API can retrieve public video records and label-related fields. It requires an approved research project and client credentials. This is observation of published records, not a local or pre-upload detector. [Research API getting started](https://developers.tiktok.com/docs/en/research-api-get-started)

There is an important documentation conflict. The Query Videos page describes `video_tag.type` and `number`, assigning AIGC 1 to creator labeling and 2 to AI-generated labeling. Pinned/liked/reposted pages use `video_tag_type` and `video_tag_number` and reverse those numbers. Interpret data in the context of its exact endpoint, preserve raw responses, and do not apply a universal numeric mapping. This product does not claim a functional TikTok tag decoder from those ambiguous codes. [Query Videos](https://developers.tiktok.com/docs/en/research-api-specs-query-videos), [Pinned Videos](https://developers.tiktok.com/docs/en/research-api-specs-query-user-pinned-videos), [Liked Videos](https://developers.tiktok.com/docs/en/research-api-specs-query-user-liked-videos)

The Direct Post API's `is_aigc` flag applies a creator disclosure. It is not a returned detection verdict. Missing research data, an absent visible label, and a negative watermark result are also different observations. [TikTok Direct Post reference](https://developers.tiktok.com/docs/en/content-posting-api-reference-direct-post)

Record any independently observed TikTok label with the uploaded source hash, post identifier, observation time, and creator-label setting. Report missing evidence as missing. Local reports cannot promise that Seedance 2.5 or any other generated clip will avoid a present or future TikTok label.

## C2PA interpretation

C2PA can associate an asset with a credential stored outside the file, including recovery through a fingerprint or invisible watermark. An offline embedded-credential scan does not query those recovery systems. Removing an embedded credential is not proof that all provenance is unrecoverable. [C2PA FAQ](https://c2pa.org/faqs/)

Use the accompanying research guide for controls, paired comparisons, sampling, and reporting limitations. No SynthID cloud service or TikTok research endpoint was authenticated or exercised during this release's local validation.
