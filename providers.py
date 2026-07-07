import os
import re
import json
import httpx
from datetime import datetime

ROLE_ENTITY_MAP = {
    "indian president": "Droupadi Murmu",
    "president of india": "Droupadi Murmu",
    "ceo of tesla": "Elon Musk",
    "tesla ceo": "Elon Musk",
    "ceo of apple": "Tim Cook",
    "apple ceo": "Tim Cook",
    "ceo of microsoft": "Satya Nadella",
    "microsoft ceo": "Satya Nadella",
    "ceo of google": "Sundar Pichai",
    "google ceo": "Sundar Pichai",
    "prime minister of india": "Narendra Modi",
    "india prime minister": "Narendra Modi",
    "president of america": "Donald Trump",
    "us president": "Donald Trump",
    "president of us": "Donald Trump",
    "president of united states": "Donald Trump",
    "ceo of nvidia": "Jensen Huang",
    "nvidia ceo": "Jensen Huang",
    "ceo of facebook": "Mark Zuckerberg",
    "ceo of meta": "Mark Zuckerberg",
    "meta ceo": "Mark Zuckerberg",
    "facebook ceo": "Mark Zuckerberg",
    "president of france": "Emmanuel Macron",
    "french president": "Emmanuel Macron",
    "prime minister of the united kingdom": "Keir Starmer",
    "prime minister of uk": "Keir Starmer",
    "uk prime minister": "Keir Starmer",
    "british prime minister": "Keir Starmer",
}

CONTEXT_STOP_WORDS = {
    "how", "old", "is", "was", "she", "he", "it", "they", "him", "her", "them",
    "his", "hers", "its", "their", "who", "where", "born", "spouse", "wife",
    "husband", "live", "lives", "capital", "president", "pm", "ceo", "the", "a",
    "an", "in", "at", "of", "show", "image", "video", "picture", "photo", "clip",
    "movie", "tell", "me", "about", "what", "does", "did", "do", "has", "have",
    "on", "to", "for", "with", "by", "photos", "images", "videos", "pictures",
    "clips", "movies", "portrait", "portraits", "photograph", "photographs",
    "give", "get", "find", "search", "view", "play", "display", "read", "write",
    "latest", "interview", "interviews", "education", "college", "university",
    "nationality", "country", "age", "birthday", "about", "and", "or", "re",
    "regarding", "details", "info", "information"
}

ENTITY_INFO_DB = {
    "Droupadi Murmu": {
        "age": "67 years old",
        "born": "June 20, 1958 in Rairangpur, India",
        "spouse": "Shyam Charan Murmu (deceased)",
        "role": "President of India (15th President)",
        "nationality": "Indian"
    },
    "Narendra Modi": {
        "age": "75 years old",
        "born": "September 17, 1950 in Vadnagar, India",
        "spouse": "Jashodaben Modi",
        "role": "Prime Minister of India",
        "nationality": "Indian"
    },
    "Elon Musk": {
        "age": "54 years old",
        "born": "June 28, 1971 in Pretoria, South Africa",
        "spouse": "Talulah Riley (divorced), Justine Wilson (divorced)",
        "role": "CEO of Tesla, SpaceX, and owner of xAI/Twitter (X)",
        "nationality": "American, South African, Canadian"
    },
    "Tim Cook": {
        "age": "65 years old",
        "born": "November 1, 1960 in Mobile, Alabama, United States",
        "spouse": "Single",
        "role": "CEO of Apple Inc.",
        "nationality": "American"
    },
    "Satya Nadella": {
        "age": "58 years old",
        "born": "August 19, 1967 in Hyderabad, India",
        "spouse": "Anupama Nadella",
        "role": "CEO of Microsoft",
        "nationality": "American"
    },
    "Sundar Pichai": {
        "age": "54 years old",
        "born": "June 10, 1972 in Madurai, India",
        "spouse": "Anjali Pichai",
        "role": "CEO of Alphabet Inc. and Google",
        "nationality": "American"
    },
    "Joe Biden": {
        "age": "83 years old",
        "born": "November 20, 1942 in Scranton, Pennsylvania, United States",
        "spouse": "Jill Biden",
        "role": "46th President of the United States",
        "nationality": "American"
    },
    "Donald Trump": {
        "age": "80 years old",
        "born": "June 14, 1946 in Queens, New York, United States",
        "spouse": "Melania Trump",
        "role": "47th President of the United States",
        "nationality": "American"
    },
    "Jensen Huang": {
        "age": "63 years old",
        "born": "February 17, 1963 in Tainan, Taiwan",
        "spouse": "Lori Huang",
        "role": "CEO and co-founder of Nvidia",
        "nationality": "American"
    },
    "Mark Zuckerberg": {
        "age": "42 years old",
        "born": "May 14, 1984 in White Plains, New York, United States",
        "spouse": "Priscilla Chan",
        "role": "CEO and co-founder of Meta Platforms (formerly Facebook)",
        "nationality": "American"
    }
}

def is_unwanted_image(url: str) -> bool:
    u = url.lower()
    return any(term in u for term in [
        "flag_of_", "/flag_", "logo_", "/logo_", "map_of_", "/map_", "seal_of_", "/seal_",
        "coat_of_arms", "emblem_", "logo", ".svg", ".svg.", "parliament", "building",
        "government", "symbol", "crest", "shield", "palace", "bhavan", "residence",
        "estate", "chamber", "senate", "congress", "assembly", "capitol", "city_hall",
        "tower", "court", "office_of", "monument"
    ])

def is_unwanted_page(title: str) -> bool:
    t = title.lower()
    return any(term in t for term in [
        "cabinet", "ministry", "government", "elections", "election", "administration",
        "premiership", "presidency", "family", "list of", "history of", "politics of",
        "supreme court", "parliament", "congress", "senate", "office of"
    ])

def is_result_relevant(resolved_subject: str, title: str) -> bool:
    s_words = [w for w in re.split(r'\s+', re.sub(r'[.,\/#!$%\^&\*;:{}=\-_`~()?]', '', resolved_subject.lower())) if w]
    t_lower = title.lower()
    content_words = [w for w in s_words if w not in CONTEXT_STOP_WORDS]
    if not content_words:
        return True
    return any(word in t_lower for word in content_words)

def resolve_entity(query: str, messages=None) -> str:
    q = query.lower().strip()
    pronoun_regex = re.compile(r'\b(he|she|it|they|him|her|them|his|hers|its|their|this|that|these|those)\b', re.IGNORECASE)
    clean_words = [w for w in re.split(r'\s+', re.sub(r'[.,\/#!$%\^&\*;:{}=\-_`~()?]', '', q)) if w]
    is_referencing_context = bool(pronoun_regex.search(q)) or (len(clean_words) > 0 and all(w in CONTEXT_STOP_WORDS for w in clean_words))
    
    if is_referencing_context and messages and len(messages) >= 3:
        # Scan assistant responses backwards
        for msg in reversed(messages[:-1]):
            if msg.get('role', '').upper() == 'ASSISTANT':
                content = msg.get('content', '')
                wiki_match = re.search(r"According to Wikipedia's article on \*\*(.*?)\*\*", content, re.IGNORECASE)
                if wiki_match:
                    return wiki_match.group(1)
                bold_match = re.search(r"\*\*(.*?)\*\*", content)
                if bold_match:
                    return bold_match.group(1)
                
                # Check for known DB entities inside assistant content
                for entity in ENTITY_INFO_DB.keys():
                    if re.search(r'\b' + re.escape(entity) + r'\b', content, re.IGNORECASE):
                        return entity

        # Fallback: scan user messages for role mapping
        for msg in reversed(messages[:-1]):
            if msg.get('role', '').lower() == 'user':
                prev_q = msg.get('content', '').lower()
                for role, entity in ROLE_ENTITY_MAP.items():
                    if role in prev_q:
                        return entity

        # Fallback 2: extract subject from previous user query
        for msg in reversed(messages[:-1]):
            if msg.get('role', '').lower() == 'user':
                prev_q = msg.get('content', '')
                cleaned_prev = re.sub(r'who is the|who is|what is the|what is|tell me about the|tell me about|info on|details of|show image of|show video of|image of|video of|photo of|picture of|clip of|movie of', '', prev_q, flags=re.IGNORECASE).strip()
                if cleaned_prev and len(cleaned_prev) > 2:
                    clean_prev_words = [w for w in re.split(r'\s+', re.sub(r'[.,\/#!$%\^&\*;:{}=\-_`~()?]', '', cleaned_prev.lower())) if w]
                    if not all(w in CONTEXT_STOP_WORDS for w in clean_prev_words):
                        return cleaned_prev

    # Check direct role mapping
    for role, entity in ROLE_ENTITY_MAP.items():
        if role in q:
            return entity

    # Context overrides
    if re.search(r'\bapple\b', q):
        context_suggests_fruit = False
        if messages:
            for msg in messages:
                text = msg.get('content', '').lower()
                if re.search(r'\b(fruit|eat|orchard|pie|juice|cider|sauce|tree|green|red|bite|delicious)\b', text):
                    context_suggests_fruit = True
                    break
        return "Apple (fruit)" if context_suggests_fruit else "Apple Inc."

    # Default cleaning
    cleaned = re.sub(r'who is the|who is|what is the|what is|tell me about the|tell me about|info on|details of|show image of|show video of|image of|video of|photo of|picture of|clip of|movie of', '', query, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r'\b(image|video|photo|picture|clip|movie|show)\b', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned if cleaned else "nature"

def clean_pexels_query(subject: str) -> str:
    cleaned = re.split(r'[.!?;:\n]', subject)[0].strip()
    cleaned = re.sub(r'^(show|give|fetch|find|search|display|get|look for|draw)\s+(me|us|a|an|the|some|any|\s+)*\s*(images|image|photos|photo|pictures|picture|videos|video|movies|movie|clips|clip)?\s*(of|for|about)?\s+', '', cleaned, flags=re.IGNORECASE)
    while True:
        prev = cleaned
        cleaned = re.sub(r'^(me|us|an|a|the|some|any|of|for|about)\s+', '', cleaned, flags=re.IGNORECASE)
        if cleaned == prev:
            break
    cleaned = re.sub(r'[.,\/#!$%\^&\*;:{}=\-_`~()?]', '', cleaned).strip()
    return cleaned if cleaned else subject

def fetch_wikipedia_image(subject: str) -> dict:
    try:
        search_url = f"https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={httpx.URL(subject)}&format=json&origin=*"
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        res = httpx.get(search_url, headers=headers, timeout=10.0)
        if res.status_code != 200:
            return None
        search_data = res.json()
        results = search_data.get("query", {}).get("search", [])
        if not results:
            return None

        for r in results[:3]:
            title = r.get("title", "")
            if is_unwanted_page(title):
                continue
            summary_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{httpx.URL(title.replace(' ', '_'))}"
            summary_res = httpx.get(summary_url, headers=headers, timeout=10.0)
            if summary_res.status_code != 200:
                continue
            summary_data = summary_res.json()
            url = summary_data.get("originalimage", {}).get("source") or summary_data.get("thumbnail", {}).get("source")
            if url and not is_unwanted_image(url):
                return {"url": url, "title": title}
                
        return None
    except Exception as e:
        print("fetch_wikipedia_image error:", e)
        return None

def fetch_wikipedia_summary(query: str, messages=None) -> str:
    try:
        resolved_subject = resolve_entity(query, messages)
        info = ENTITY_INFO_DB.get(resolved_subject)
        attribute_response = ""
        if info:
            q_lower = query.lower()
            if any(term in q_lower for term in ["old", "age", "born", "birthday", "birth", "date of birth"]):
                attribute_response = f"**{resolved_subject}** is **{info['age']}** (born {info['born']}).\n\n"
            elif any(term in q_lower for term in ["spouse", "wife", "husband", "married", "marriage"]):
                attribute_response = f"The spouse of **{resolved_subject}** is **{info['spouse']}**.\n\n"
            elif any(term in q_lower for term in ["role", "office", "title", "who is"]):
                attribute_response = f"**{resolved_subject}** is the **{info['role']}**.\n\n"
            elif any(term in q_lower for term in ["nationality", "country"]):
                attribute_response = f"**{resolved_subject}**'s nationality is **{info['nationality']}**.\n\n"

        search_url = f"https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={httpx.URL(resolved_subject)}&format=json&origin=*"
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        res = httpx.get(search_url, headers=headers, timeout=10.0)
        if res.status_code != 200:
            raise Exception("Search request failed")
        search_data = res.json()
        results = search_data.get("query", {}).get("search", [])
        
        title = ""
        for r in results[:5]:
            t = r.get("title", "")
            if not is_unwanted_page(t) and is_result_relevant(resolved_subject, t):
                title = t
                break
        if not title and results:
            for r in results:
                if not is_unwanted_page(r.get("title", "")):
                    title = r.get("title", "")
                    break
            if not title:
                title = results[0].get("title", "")

        if not title:
            if attribute_response:
                return attribute_response.strip()
            return f"I searched Wikipedia for \"{resolved_subject}\" but couldn't find any matching articles."

        summary_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{httpx.URL(title.replace(' ', '_'))}"
        summary_res = httpx.get(summary_url, headers=headers, timeout=10.0)
        if summary_res.status_code != 200:
            if attribute_response:
                return f"{attribute_response}*Wikipedia summary could not be retrieved.*"
            raise Exception("Summary request failed")

        summary_data = summary_res.json()
        summary_text = summary_data.get("extract", "")
        if not summary_text:
            if attribute_response:
                return f"{attribute_response}*Wikipedia summary could not be retrieved.*"
            return f"I found the Wikipedia article for \"**{title}**\", but it didn't contain a readable text summary."

        page_url = summary_data.get("content_urls", {}).get("desktop", {}).get("page") or f"https://en.wikipedia.org/wiki/{httpx.URL(title)}"
        return f"{attribute_response}According to Wikipedia's article on **{title}**:\n\n{summary_text}\n\n*Read more on [Wikipedia]({page_url})*"
    except Exception as e:
        print("Wikipedia fetch error:", e)
        return f"I encountered an issue trying to fetch information from Wikipedia: {str(e)}"

def fetch_pexels_image(query: str) -> str:
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return None
    cleaned = clean_pexels_query(query)
    try:
        url = f"https://api.pexels.com/v1/search?query={httpx.URL(cleaned)}&per_page=1"
        headers = {
            "Authorization": key,
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        res = httpx.get(url, headers=headers, timeout=10.0)
        if res.status_code != 200:
            return None
        data = res.json()
        photos = data.get("photos", [])
        if photos:
            return photos[0].get("src", {}).get("large")
        return None
    except Exception as e:
        print("fetch_pexels_image error:", e)
        return None

def fetch_pexels_video(query: str) -> str:
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return None
    cleaned = clean_pexels_query(query)
    try:
        url = f"https://api.pexels.com/v1/videos/search?query={httpx.URL(cleaned)}&per_page=1"
        headers = {
            "Authorization": key,
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        res = httpx.get(url, headers=headers, timeout=10.0)
        if res.status_code != 200:
            return None
        data = res.json()
        videos = data.get("videos", [])
        if videos:
            files = videos[0].get("video_files", [])
            mp4_file = next((f for f in files if f.get("file_type") == "video/mp4" or ".mp4" in f.get("link", "")), None)
            if mp4_file:
                return mp4_file.get("link")
            return files[0].get("link") if files else None
        return None
    except Exception as e:
        print("fetch_pexels_video error:", e)
        return None

def get_model_stream(config: dict, messages: list, system_prompt: str = ""):
    provider = config.get("provider")
    model_name = config.get("modelName")
    api_key = config.get("apiKey")
    base_url = config.get("baseUrl")

    openrouter_key = os.environ.get("OPENROUTER_API_KEY")
    is_openrouter_placeholder = not openrouter_key or "placeholder" in openrouter_key.lower() or openrouter_key == ""
    is_placeholder_key = not api_key or "placeholder" in api_key.lower() or api_key == "" or api_key == "mocked"
    use_openrouter = bool(openrouter_key) and not is_openrouter_placeholder and is_placeholder_key

    # Strict prompt injection
    active_system_prompt = system_prompt or ""
    facts_prompt = """[System Instruction: Current date is June 17, 2026. Note that you MUST follow these 5 rules strictly:

Rule 1: ENTITY CONSISTENCY RULE
Maintain a single source of truth throughout the conversation.
When answering a question about a person, store and stick to the resolved entity (Current Topic).
All future responses must remain consistent with the stored entity unless new information changes the topic.
- Example: If the current topic is Donald Trump, all subsequent questions (e.g., "how old is he?", "show his image") must refer to Donald Trump. Do not switch to Joe Biden, Barack Obama, or anyone else during the conversation unless requested.
- Wrap the primary name of the resolved entity in double asterisks on its first mention (e.g. **Donald Trump**, **Narendra Modi**).

Rule 2: FACT VERIFICATION RULE
For time-sensitive facts (Presidents, Prime Ministers, CEOs, current events, sports results, elections):
- Do not rely solely on your general training memory.
- Verify the fact before answering, prioritizing present-day facts over historical facts.
- Do not use outdated information from training data if newer verified information is available.

Rule 3: ANSWER-IMAGE CONSISTENCY CHECK
Before returning an image, verify that the entity in your text response and the entity in the image request match exactly. Never mix them.

Rule 4: CURRENT FACT VALIDATION RULE
Before answering time-sensitive questions:
1. Determine if the information is time-sensitive.
2. If time-sensitive, do not rely solely on stored memory.
3. Use the most recent available information source.
4. Verify that the answer is current.
5. Generate the response using verified current information.

Rule 5: TEMPORAL AWARENESS RULE
For every answer, ask yourself: "Is this fact likely to change over time?" If YES, treat it as dynamic, verify it against the 2026 facts below, and do not assume training data is current.

Verified current office-holders for 2026:
- President of the United States of America (USA / US): Donald Trump (47th President)
- President of India: Droupadi Murmu
- Prime Minister of India: Narendra Modi
- Prime Minister of the United Kingdom (UK): Keir Starmer
- President of France: Emmanuel Macron
- CEO of Tesla: Elon Musk
- CEO of Apple: Tim Cook
- CEO of Microsoft: Satya Nadella
- CEO of Google/Alphabet: Sundar Pichai
- CEO of Nvidia: Jensen Huang
- CEO of Meta/Facebook: Mark Zuckerberg
Always prioritize these current facts to answer questions about who holds these roles currently.]"""

    active_system_prompt = f"{active_system_prompt}\n\n{facts_prompt}" if active_system_prompt else facts_prompt

    # Image / Video intercepts
    last_message = messages[-1].get("content", "") if messages else ""
    query_lower = last_message.lower().strip()
    is_image_request = bool(re.search(r'\b(image|images|picture|pictures|photo|photos|portrait|portraits|photograph|photographs|draw|paint|painting|sketch|illustration|show me|give me)\b', query_lower)) and "[Attachment:" not in last_message
    is_video_request = bool(re.search(r'\b(video|videos|movie|movies|clip|clips|watch|play video|play clip)\b', query_lower)) and "[Attachment:" not in last_message

    if is_image_request:
        subject = resolve_entity(last_message, messages)
        image_url = None
        source_name = "Pexels"

        is_proper_noun = (
            bool(re.match(r'^[A-Z]', subject)) or 
            any(role in subject.lower() for role in ROLE_ENTITY_MAP.keys()) or
            any(ent.lower() in subject.lower() for ent in ENTITY_INFO_DB.keys()) or
            bool(re.search(r'\b(who|president|pm|prime minister|ceo|founder|scientist|actor|singer|player|politician|king|queen|chancellor|governor|mayor)\b', last_message.lower()))
        )

        if is_proper_noun:
            wiki_img = fetch_wikipedia_image(subject)
            if wiki_img:
                image_url = wiki_img["url"]
                source_name = "Wikipedia"

        if not image_url and os.environ.get("PEXELS_API_KEY"):
            image_url = fetch_pexels_image(subject)
            source_name = "Pexels"

        if not image_url:
            wiki_img = fetch_wikipedia_image(subject)
            if wiki_img:
                image_url = wiki_img["url"]
                source_name = "Wikipedia"

        if image_url:
            cleaned_subject = clean_pexels_query(subject)
            active_system_prompt += f'\n\n[System Instruction: The user is asking to see an image/photo. A verified high-quality image from {source_name} matching their request is available at the URL: "{image_url}". You MUST display this image in your response using markdown syntax: ![{cleaned_subject}]({image_url}) and note that the image is sourced from {source_name}.]'

    elif is_video_request:
        subject = resolve_entity(last_message, messages)
        video_url = None
        if os.environ.get("PEXELS_API_KEY"):
            video_url = fetch_pexels_video(subject)
        if video_url:
            cleaned_subject = clean_pexels_query(subject)
            active_system_prompt += f'\n\n[System Instruction: The user is asking to see a video. A verified video from Pexels matching their request is available at the URL: "{video_url}". You MUST display this video in your response using markdown syntax: ![{cleaned_subject}]({video_url}) and note that the video is sourced from Pexels. The frontend will automatically render this markdown video as a playable video player.]'

    # Simulated Stream for Demo Mode
    if is_placeholder_key and (is_openrouter_placeholder or not openrouter_key):
        yield from create_simulated_stream(model_name, messages, is_image_request, is_video_request, last_message)
        return

    # Call OpenRouter or upstream directly
    try:
        if use_openrouter:
            url = "https://openrouter.ai/api/v1/chat/completions"
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {openrouter_key}",
                "HTTP-Referer": "http://localhost:3000",
                "X-Title": "Gen AI"
            }
            open_model = model_name
            if model_name == "gpt-4o-mini":
                open_model = "openai/gpt-4o-mini"
            elif model_name == "gemini-2.5-flash":
                open_model = "google/gemini-2.5-flash"
            elif model_name in ["claude-3-5-sonnet-latest", "claude-3-5-sonnet"]:
                open_model = "~anthropic/claude-sonnet-latest"

            formatted = [{"role": "system", "content": active_system_prompt}]
            formatted.extend(messages)

            payload = {
                "model": open_model,
                "messages": formatted,
                "max_tokens": 2000,
                "stream": True
            }

            with httpx.Client() as client:
                with client.stream("POST", url, headers=headers, json=payload, timeout=60.0) as r:
                    if r.status_code != 200:
                        raise Exception(f"OpenRouter error ({r.status_code}): {r.read().decode('utf-8')}")
                    for chunk in r.iter_lines():
                        if not chunk:
                            continue
                        yield chunk.encode('utf-8') + b'\n'
        else:
            # Direct Upstream endpoints (Gemini / OpenAI / Anthropic)
            yield from call_direct_provider(provider, model_name, api_key, messages, active_system_prompt)
    except Exception as e:
        print("get_model_stream error:", e)
        yield f"data: {json.dumps({'error': str(e)})}\n\n".encode('utf-8')

def create_simulated_stream(model_name: str, messages: list, is_image_request: bool, is_video_request: bool, last_message: str):
    # Replicate the Next.js simulated responses
    subject = resolve_entity(last_message, messages)
    if is_image_request:
        wiki_img = fetch_wikipedia_image(subject)
        url = wiki_img["url"] if wiki_img else f"https://loremflickr.com/800/600/{clean_pexels_query(subject)}"
        src = "Wikipedia" if wiki_img else "LoremFlickr"
        text = f"Here is a high-resolution photo of **{subject}** matching your request:\n\n![{subject}]({url})\n\n*Source: {src}*"
    elif is_video_request:
        text = f"Here is a related video clip about **{subject}** matching your request:\n\n![{subject}](https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/BigBuckBunny.mp4)\n\n*Source: Pexels Video*"
    elif "search" in last_message.lower():
        text = f"According to Wikipedia articles and recent live index searches, here are search results for **{subject}**:\n- **Overview**: Recent references highlight ongoing updates.\n- **Links**: Source references can be viewed on [Wikipedia](https://en.wikipedia.org/wiki/{httpx.URL(subject)})."
    else:
        # Check if subject is a known DB entity
        info = ENTITY_INFO_DB.get(subject)
        if info:
            text = f"**{subject}** is the **{info['role']}**. They are **{info['age']}**, born {info['born']}, nationality {info['nationality']}."
        else:
            text = f"Hello! I am a simulated response from **Gen AI** running on model `{model_name}`. Since you are running in demo mode, I can provide simulated help with code, questions, or text analysis."

    # Chunk the output into SSE streams
    words = text.split(" ")
    for i in range(0, len(words), 3):
        chunk_words = " ".join(words[i:i+3]) + (" " if i+3 < len(words) else "")
        chunk = {
            "choices": [{
                "delta": {
                    "content": chunk_words
                }
            }]
        }
        yield f"data: {json.dumps(chunk)}\n\n".encode('utf-8')
        import time
        time.sleep(0.05)

def call_direct_provider(provider: str, model_name: str, api_key: str, messages: list, system_prompt: str):
    if provider == "google":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:streamGenerateContent?key={api_key}"
        contents = [{"role": "model" if m.get("role") == "assistant" else "user", "parts": [{"text": m.get("content")}]} for m in messages]
        payload = {"contents": contents}
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

        with httpx.Client() as client:
            with client.stream("POST", url, json=payload, timeout=60.0) as r:
                if r.status_code != 200:
                    raise Exception(f"Gemini error ({r.status_code}): {r.read().decode('utf-8')}")
                for chunk in r.iter_lines():
                    if not chunk:
                        continue
                    yield chunk.encode('utf-8') + b'\n'
    else:
        # Replicate OpenAI stream calls
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}"}
        formatted = [{"role": "system", "content": system_prompt}]
        formatted.extend(messages)
        payload = {"model": model_name, "messages": formatted, "stream": True}

        with httpx.Client() as client:
            with client.stream("POST", url, headers=headers, json=payload, timeout=60.0) as r:
                if r.status_code != 200:
                    raise Exception(f"Upstream error ({r.status_code}): {r.read().decode('utf-8')}")
                for chunk in r.iter_lines():
                    if not chunk:
                        continue
                    yield chunk.encode('utf-8') + b'\n'
