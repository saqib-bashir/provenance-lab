# Research reference log

Reviewed 13 December 2026. The links below support the stated claims. Platform descriptions are public accounts of behavior, not access to the production classifiers. The date in each entry is the publication or update date where established. Preserve a dated copy of each applicable policy with the study records.

| ID | Source and date | Use in this project |
|---|---|---|
| M1 | Meta, [Labeling AI-generated images](https://about.fb.com/news/2024/02/labeling-ai-generated-images-on-facebook-instagram-and-threads/), February 2024 | Identifies C2PA and IPTC image indicators. Discusses invisible marks on Meta's own images. Does not establish universal third-party watermark recognition. |
| M2 | Meta, [Approach to labeling generated and manipulated media](https://about.fb.com/news/2024/04/metas-approach-to-labeling-ai-generated-content-and-manipulated-media/), April 2024, updated December 2, 2026 | Industry signals and self-disclosure, post versus menu, and recommendation eligibility. A reach notice and a visible label are distinct outcomes. |
| T1 | TikTok, [Partnering with industry to advance AI transparency and literacy](https://newsroom.tiktok.com/partnering-with-industry-to-advance-ai-transparency-and-literacy?lang=en-GB), May 2024 | Describes automatic labeling of qualifying third-party content using Content Credentials. |
| T2 | TikTok, [More ways to spot, shape and understand AI-generated content](https://newsroom.tiktok.com/more-ways-to-spot-shape-and-understand-ai-content?lang=en), November 2025 | Creator labels, detection models, C2PA and tests of proprietary invisible watermarking. Does not specify a Seedance classifier or thresholds. |
| O1 | OpenAI, [Advancing content provenance](https://openai.com/index/advancing-content-provenance/), May 19, 2026, updated October 5 | Independent C2PA and SynthID channels for supported imagery. A negative result cannot establish human origin. |
| O2 | OpenAI, [Verification service](https://openai.com/research/verify/) | Optional external verification of supported OpenAI signals. No files are sent to it by this app. |
| O3 | OpenAI, [Image generation model identifiers](https://developers.openai.com/api/reference/resources/responses/methods/create) and [GPT Image 2.5 Sunburst](https://developers.openai.com/api/docs/models/gpt-image-2.5-sunburst) | Source-model suggestions for Sunburst and Flare, including 2.5 and 2.6. Model selection is a user declaration. |
| I1 | IPTC, [Photo Metadata Standard 2023.2, §11.10](https://iptc.org/std/photometadata/specification/IPTC-PhotoMetadata-2023.2.html) and [Digital Source Type](https://metawatch.iptc.org/dst/) | XMP source property and distinction between generated media and generative edits. Values are assertions whose reliability varies. |
| A1 | Adobe, [MPEG4 handler](https://github.com/adobe/XMP-Toolkit-SDK/blob/main/XMPFiles/source/FileHandlers/MPEG4_Handler.cpp) and [ISO Base Media constants](https://github.com/adobe/XMP-Toolkit-SDK/blob/main/XMPFiles/source/FormatSupport/ISOBaseMedia_Support.hpp) | Identifies the top-level XMP UUID and its 16-byte identifier. No assumption about other UUID boxes. |

## Earlier implementation sources

The research guide, platform processing guide, detector access notes and source comments retain their original citations. These supporting references were inherited from earlier versions and are separate from the review above.

- [C2PA specification 2.4](https://spec.c2pa.org/specifications/specifications/2.4/specs/C2PA_Specification.html) and [Python SDK reader settings](https://github.com/contentauth/c2pa-python/blob/main/docs/context-settings.md) cover the credential container and offline settings.
- [Gemini verification help](https://support.google.com/gemini/answer/16722517) and [TikTok creator help](https://support.tiktok.com/en/using-tiktok/creating-videos/ai-generated-content) describe user-facing verification and disclosure.

## Additional links cited by earlier project documents

- [c2pa.org · ](https://c2pa.org/faqs/) in DETECTOR_ACCESS.md, RESEARCH_GUIDE.md
- [deepmind.google · ](https://deepmind.google/models/synthid/) in DETECTOR_ACCESS.md, RESEARCH_GUIDE.md
- [developers.google.com · riff_container](https://developers.google.com/speed/webp/docs/riff_container) in AUDIT.md
- [developers.tiktok.com · content-posting-api-reference-direct-post](https://developers.tiktok.com/docs/en/content-posting-api-reference-direct-post) in DETECTOR_ACCESS.md
- [developers.tiktok.com · research-api-get-started](https://developers.tiktok.com/docs/en/research-api-get-started) in DETECTOR_ACCESS.md
- [developers.tiktok.com · research-api-specs-query-user-liked-videos](https://developers.tiktok.com/docs/en/research-api-specs-query-user-liked-videos) in DETECTOR_ACCESS.md
- [developers.tiktok.com · research-api-specs-query-user-pinned-videos](https://developers.tiktok.com/docs/en/research-api-specs-query-user-pinned-videos) in DETECTOR_ACCESS.md
- [developers.tiktok.com · research-api-specs-query-videos](https://developers.tiktok.com/docs/en/research-api-specs-query-videos) in DETECTOR_ACCESS.md
- [docs.cloud.google.com · ai-content-detection](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/ai-content-detection) in DETECTOR_ACCESS.md
- [docs.cloud.google.com · vertexai.preview.vision_models.WatermarkVerificationModel](https://docs.cloud.google.com/python/docs/reference/vertexai/latest/vertexai.preview.vision_models.WatermarkVerificationModel) in DETECTOR_ACCESS.md
- [docs.cloud.google.com · genai-vertexai-sdk](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/deprecations/genai-vertexai-sdk) in DETECTOR_ACCESS.md
- [engineering.fb.com · ](https://engineering.fb.com/2025/11/17/ios/enhancing-hdr-on-instagram-for-ios-with-dolby-vision/) in PLATFORM_PROCESSING.md
- [ffmpeg.org · ffmpeg.html#Advanced-options](https://ffmpeg.org/ffmpeg.html#Advanced-options) in PLATFORM_PROCESSING.md
- [github.com · synthid-text](https://github.com/google-deepmind/synthid-text) in DETECTOR_ACCESS.md
- [seed.bytedance.com · seedance2_5](https://seed.bytedance.com/en/seedance2_5) in RESEARCH_GUIDE.md
- [www.byteplus.com · dreamina-seedance2-5](https://www.byteplus.com/en/blog/dreamina-seedance2-5) in RESEARCH_GUIDE.md

## Verified video cleanup · 13 December 2026

- F1. [FFmpeg command line](https://ffmpeg.org/ffmpeg.html) covers stream copying, metadata mapping, timestamp handling and demuxer time bases.
- F2. [FFmpeg format documentation](https://ffmpeg.org/ffmpeg-formats.html) describes framehash and streamhash. This tool explicitly selects SHA-256 and a decoded audio format.
- F3. [FFmpeg hash muxer source](https://github.com/FFmpeg/FFmpeg/blob/master/libavformat/hashenc.c) documents the legacy and version 2 streamhash output layouts.
