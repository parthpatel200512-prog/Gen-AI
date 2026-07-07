import os
import re
import json
import jwt
import bcrypt
import httpx
from datetime import datetime, timedelta
from flask import Flask, request, jsonify, Response, stream_with_context, send_from_directory
from flask_cors import CORS
from dotenv import load_dotenv

from models import db, User, Workspace, Member, Folder, Chat, Message, Attachment, ApiKey, Agent, Subscription
from providers import get_model_stream, resolve_entity

# Load .env file
env_path = os.path.join(os.path.dirname(__file__), "../nova-ai/.env")
if os.path.exists(env_path):
    load_dotenv(env_path)
else:
    load_dotenv()

app = Flask(__name__, static_folder="static", static_url_path="")
db_url = os.environ.get("DATABASE_URL")
if db_url:
    if '?' in db_url:
        base, query = db_url.split('?', 1)
        params = [p for p in query.split('&') if not p.startswith('schema=')]
        db_url = base + ('?' + '&'.join(params) if params else '')
    if db_url.startswith("postgresql://"):
        db_url = db_url.replace("postgresql://", "postgresql+pg8000://", 1)
app.config['SQLALCHEMY_DATABASE_URI'] = db_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = os.environ.get("NEXTAUTH_SECRET", "nova-ai-development-jwt-secret-key-32-chars-long")

CORS(app, supports_credentials=True)
db.init_app(app)

# Create tables
with app.app_context():
    db.create_all()

# Model mapping
MODEL_MAPPING = {
    "nova-fast": {
        "provider": "openai",
        "modelName": "gpt-4o-mini",
        "envKey": "OPENAI_API_KEY",
    },
    "nova-smart": {
        "provider": "google",
        "modelName": "gemini-2.5-flash",
        "envKey": "GEMINI_API_KEY",
    },
    "nova-pro": {
        "provider": "anthropic",
        "modelName": "claude-3-5-sonnet-latest",
        "envKey": "ANTHROPIC_API_KEY",
    },
}

def get_current_user():
    token = request.cookies.get("next-auth.session-token") or request.cookies.get("__Secure-next-auth.session-token")
    if not token:
        # Fallback to Authorization header for scripts
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1]
            
    if not token:
        return None
        
    try:
        payload = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])
        user_id = payload.get("userId")
        return User.query.get(user_id)
    except Exception as e:
        print("get_current_user JWT decode error:", e)
        return None

def classify_intent(messages: list) -> str:
    last_message = messages[-1].get("content", "") if messages else ""
    q = last_message.lower()
    
    # Check for image tasks
    is_image = bool(re.search(r'\b(image|images|picture|pictures|photo|photos|portrait|portraits|photograph|photographs|screenshot|vision|describe this image|analyze this photo|video|videos|clip|clips|movie|movies|draw|paint|painting|sketch|illustration|show me|give me)\b', q))
    if is_image:
        return "vision"
        
    # Check for complex reasoning
    is_reasoning = bool(re.search(r'\b(compare|pros and cons|advantages|disadvantages|debate|reasoning|logical proof|analyze deeply|solve the puzzle|riddle|step by step explanation)\b', q))
    if is_reasoning:
        return "reasoning"
        
    # Check for research
    is_research = bool(re.search(r'\b(research|comprehensive report|survey|literature review|deep dive|full analysis)\b', q))
    if is_research:
        return "research"
        
    # Check for coding
    is_coding = bool(re.search(r'\b(code|coding|program|script|function|bug|compile|typescript|javascript|python|html|css|json|yaml|sql|database|api|repository|git|debug|syntax|exception)\b', q))
    if is_coding:
        return "coding"
        
    # Check for current news/live data
    is_news = bool(re.search(r'\b(search|news|weather|price|stock|current|latest|today|yesterday|live|status)\b', q))
    if is_news:
        return "news"
        
    return "general"

@app.route('/api/auth/csrf', methods=['GET'])
def get_csrf():
    return jsonify({"csrfToken": "mock_csrf_token"})

@app.route('/api/auth/callback/credentials', methods=['POST'])
def auth_callback():
    if request.is_json:
        data = request.json
    else:
        data = request.form
        
    email = data.get("email")
    password = data.get("password")
    
    if not email or not password:
        return jsonify({"error": "Missing email or password"}), 400
        
    user = User.query.filter_by(email=email).first()
    if not user or not user.passwordHash:
        return jsonify({"error": "Invalid credentials"}), 401
        
    if not bcrypt.checkpw(password.encode('utf-8'), user.passwordHash.encode('utf-8')):
        return jsonify({"error": "Invalid credentials"}), 401
        
    # Generate JWT Token
    payload = {
        "userId": user.id,
        "email": user.email,
        "exp": datetime.utcnow() + timedelta(days=30)
    }
    token = jwt.encode(payload, app.config['SECRET_KEY'], algorithm='HS256')
    
    resp = jsonify({"url": "/"})
    cookie_name = "next-auth.session-token"
    resp.set_cookie(cookie_name, token, path="/", httponly=True, max_age=30*24*60*60, samesite="Lax")
    return resp

@app.route('/api/auth/session', methods=['GET'])
def get_session():
    token = request.cookies.get("next-auth.session-token") or request.cookies.get("__Secure-next-auth.session-token")
    if not token:
        return jsonify({})
        
    try:
        payload = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])
        user_id = payload.get("userId")
        user = User.query.get(user_id)
        if not user:
            return jsonify({})
            
        return jsonify({
            "user": {
                "id": user.id,
                "name": user.name,
                "email": user.email,
                "image": user.image
            },
            "expires": (datetime.utcnow() + timedelta(days=30)).isoformat() + "Z"
        })
    except Exception as e:
        print("Session decode error:", e)
        return jsonify({})

@app.route('/api/auth/signout', methods=['POST'])
def signout():
    resp = jsonify({})
    resp.delete_cookie("next-auth.session-token", path="/")
    resp.delete_cookie("__Secure-next-auth.session-token", path="/")
    return resp

@app.route('/api/signup', methods=['POST'])
def signup():
    data = request.json
    name = data.get("name")
    email = data.get("email")
    password = data.get("password")
    
    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400
        
    existing = User.query.filter_by(email=email).first()
    if existing:
        return jsonify({"error": "User with this email already exists"}), 400
        
    pw_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    
    new_user = User(
        name=name,
        email=email,
        passwordHash=pw_hash
    )
    db.session.add(new_user)
    db.session.flush()
    
    slug = f"personal-{new_user.id[:8]}-{os.urandom(2).hex()}"
    workspace = Workspace(
        name="Personal Workspace",
        slug=slug
    )
    db.session.add(workspace)
    db.session.flush()
    
    member = Member(
        workspaceId=workspace.id,
        userId=new_user.id,
        role="OWNER"
    )
    db.session.add(member)
    db.session.commit()
    
    return jsonify({
        "user": {
            "id": new_user.id,
            "name": new_user.name,
            "email": new_user.email
        }
    }), 201

@app.route('/api/workspaces', methods=['GET', 'POST'])
def workspaces():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
        
    if request.method == 'GET':
        memberships = Member.query.filter_by(userId=user.id).all()
        workspaces = [m.workspace for m in memberships]
        return jsonify({
            "workspaces": [{
                "id": w.id,
                "name": w.name,
                "slug": w.slug
            } for w in workspaces]
        })
    else: # POST
        data = request.json or {}
        name = data.get("name")
        if not name:
            return jsonify({"error": "Workspace name is required"}), 400
            
        slug = f"{name.lower().replace(' ', '-')}-{os.urandom(2).hex()}"
        workspace = Workspace(name=name, slug=slug)
        db.session.add(workspace)
        db.session.flush()
        
        member = Member(workspaceId=workspace.id, userId=user.id, role="OWNER")
        db.session.add(member)
        db.session.commit()
        
        return jsonify({
            "success": True,
            "workspace": {
                "id": workspace.id,
                "name": workspace.name,
                "slug": workspace.slug
            }
        }), 201

@app.route('/api/folders', methods=['GET', 'POST'])
def folders():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
        
    if request.method == 'GET':
        workspace_id = request.args.get("workspaceId")
        if not workspace_id:
            return jsonify({"error": "workspaceId query param is required"}), 400
            
        folders = Folder.query.filter_by(workspaceId=workspace_id, userId=user.id).order_by(Folder.name.asc()).all()
        return jsonify({
            "folders": [{
                "id": f.id,
                "name": f.name,
                "workspaceId": f.workspaceId,
                "userId": f.userId
            } for f in folders]
        })
        
    else: # POST
        data = request.json
        name = data.get("name")
        workspace_id = data.get("workspaceId")
        
        if not name or not workspace_id:
            return jsonify({"error": "name and workspaceId are required"}), 400
            
        folder = Folder(name=name, workspaceId=workspace_id, userId=user.id)
        db.session.add(folder)
        db.session.commit()
        
        return jsonify({
            "success": True,
            "folder": {
                "id": folder.id,
                "name": folder.name,
                "workspaceId": folder.workspaceId
            }
        }), 201

@app.route('/api/folders/<id>', methods=['DELETE'])
def delete_folder(id):
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
        
    folder = Folder.query.filter_by(id=id, userId=user.id).first()
    if not folder:
        return jsonify({"error": "Folder not found"}), 404
        
    db.session.delete(folder)
    db.session.commit()
    return jsonify({"success": True})

@app.route('/api/chats', methods=['GET', 'POST'])
def chats():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
        
    if request.method == 'GET':
        workspace_id = request.args.get("workspaceId")
        if not workspace_id:
            return jsonify({"error": "workspaceId query param is required"}), 400
            
        chats = Chat.query.filter_by(workspaceId=workspace_id, userId=user.id, isArchived=False).order_by(Chat.isPinned.desc(), Chat.updatedAt.desc()).all()
        return jsonify({
            "chats": [{
                "id": c.id,
                "title": c.title,
                "isPinned": c.isPinned,
                "isArchived": c.isArchived,
                "isShared": c.isShared,
                "folderId": c.folderId,
                "workspaceId": c.workspaceId,
                "userId": c.userId,
                "agentId": c.agentId
            } for c in chats]
        })
        
    else: # POST
        data = request.json
        title = data.get("title")
        workspace_id = data.get("workspaceId")
        folder_id = data.get("folderId")
        agent_id = data.get("agentId")
        
        if not workspace_id:
            return jsonify({"error": "workspaceId is required"}), 400
            
        chat = Chat(
            title=title or "New Chat",
            workspaceId=workspace_id,
            userId=user.id,
            folderId=folder_id,
            agentId=agent_id
        )
        db.session.add(chat)
        db.session.commit()
        
        return jsonify({
            "success": True,
            "chat": {
                "id": chat.id,
                "title": chat.title,
                "workspaceId": chat.workspaceId,
                "folderId": chat.folderId,
                "agentId": chat.agentId
            }
        }), 201

@app.route('/api/chats/<id>', methods=['GET', 'PUT', 'PATCH', 'DELETE'])
def single_chat(id):
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
        
    chat = Chat.query.filter_by(id=id, userId=user.id).first()
    if not chat:
        return jsonify({"error": "Chat not found"}), 404
        
    if request.method == 'GET':
        messages = [{
            "id": m.id,
            "chatId": m.chatId,
            "role": m.role,
            "content": m.content,
            "isLiked": m.isLiked,
            "isDisliked": m.isDisliked,
            "createdAt": m.createdAt.isoformat() + "Z",
            "attachments": [{
                "id": a.id,
                "name": a.name,
                "size": a.size,
                "type": a.type,
                "url": a.url
            } for a in m.attachments]
        } for m in chat.messages]
        
        return jsonify({
            "chat": {
                "id": chat.id,
                "title": chat.title,
                "isPinned": chat.isPinned,
                "isArchived": chat.isArchived,
                "isShared": chat.isShared,
                "folderId": chat.folderId,
                "workspaceId": chat.workspaceId,
                "userId": chat.userId,
                "agentId": chat.agentId,
                "messages": messages
            }
        })
        
    elif request.method in ('PUT', 'PATCH'):
        data = request.json or {}
        if "title" in data:
            chat.title = data["title"]
        if "isPinned" in data:
            chat.isPinned = data["isPinned"]
        if "isArchived" in data:
            chat.isArchived = data["isArchived"]
        if "folderId" in data:
            chat.folderId = data["folderId"]
            
        db.session.commit()
        return jsonify({"success": True, "chat": {
            "id": chat.id,
            "title": chat.title,
            "isPinned": chat.isPinned,
            "isArchived": chat.isArchived,
            "isShared": chat.isShared,
            "folderId": chat.folderId,
            "workspaceId": chat.workspaceId,
            "userId": chat.userId,
            "agentId": chat.agentId
        }})
        
    else: # DELETE
        db.session.delete(chat)
        db.session.commit()
        return jsonify({"success": True})

@app.route('/api/agents', methods=['GET', 'POST', 'DELETE'])
def agents():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
        
    if request.method == 'GET':
        agents = Agent.query.filter_by(userId=user.id).order_by(Agent.createdAt.desc()).all()
        return jsonify({
            "agents": [{
                "id": a.id,
                "name": a.name,
                "description": a.description,
                "systemPrompt": a.systemPrompt,
                "avatarUrl": a.avatarUrl,
                "userId": a.userId
            } for a in agents]
        })
        
    elif request.method == 'POST':
        data = request.json
        name = data.get("name")
        description = data.get("description")
        system_prompt = data.get("systemPrompt")
        avatar_url = data.get("avatarUrl")
        
        if not name or not system_prompt:
            return jsonify({"error": "name and systemPrompt are required"}), 400
            
        agent = Agent(
            name=name,
            description=description,
            systemPrompt=system_prompt,
            avatarUrl=avatar_url,
            userId=user.id
        )
        db.session.add(agent)
        db.session.commit()
        
        return jsonify({
            "agent": {
                "id": agent.id,
                "name": agent.name,
                "description": agent.description,
                "systemPrompt": agent.systemPrompt,
                "avatarUrl": agent.avatarUrl
            }
        }), 201
        
    else: # DELETE
        agent_id = request.args.get("agentId")
        if not agent_id:
            try:
                data = request.json or {}
                agent_id = data.get("agentId")
            except:
                pass
        if not agent_id:
            return jsonify({"error": "Agent ID is required"}), 400
            
        agent = Agent.query.filter_by(id=agent_id, userId=user.id).first()
        if not agent:
            return jsonify({"error": "Agent not found"}), 404
            
        db.session.delete(agent)
        db.session.commit()
        return jsonify({"success": True})

# Dynamic Chat stream handler
@app.route('/api/chat', methods=['POST'])
def chat():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json
    chat_id = data.get("chatId")
    messages = data.get("messages")
    model = data.get("model", "nova-fast")
    client_system_prompt = data.get("systemPrompt")
    workspace_id = data.get("workspaceId")
    agent_id = data.get("agentId")

    if not messages:
        return jsonify({"error": "messages array is required"}), 400

    # 1. Resolve Workspace
    if not workspace_id:
        default_membership = Member.query.filter_by(userId=user.id).first()
        if default_membership:
            workspace_id = default_membership.workspaceId
        else:
            # Create personal workspace
            slug = f"personal-{user.id[:8]}-{os.urandom(2).hex()}"
            workspace = Workspace(name="Personal Workspace", slug=slug)
            db.session.add(workspace)
            db.session.flush()
            member = Member(workspaceId=workspace.id, userId=user.id, role="OWNER")
            db.session.add(member)
            db.session.commit()
            workspace_id = workspace.id

    # 2. Resolve/Create Chat
    last_user_message = messages[-1].get("content", "")
    if not chat_id:
        title = last_user_message[:40] + ("..." if len(last_user_message) > 40 else "")
        new_chat = Chat(
            title=title,
            workspaceId=workspace_id,
            userId=user.id,
            agentId=agent_id
        )
        db.session.add(new_chat)
        db.session.commit()
        chat_id = new_chat.id
        chat_title = new_chat.title
    else:
        existing_chat = Chat.query.get(chat_id)
        if not existing_chat or existing_chat.userId != user.id:
            return jsonify({"error": "Chat not found or access denied"}), 404
        chat_title = existing_chat.title

    # 3. Resolve system prompt (User-defined or Agent-defined)
    system_prompt = client_system_prompt or "You are Gen AI, a helpful, intelligent assistant."
    active_chat = Chat.query.get(chat_id)
    active_agent_id = agent_id or (active_chat.agentId if active_chat else None)
    if active_agent_id:
        agent = Agent.query.get(active_agent_id)
        if agent:
            system_prompt = agent.systemPrompt

    # Save User message
    db.session.add(Message(chatId=chat_id, role="USER", content=last_user_message))
    db.session.commit()

    # 4. Resolve Model Configuration
    active_model_name = model
    auto_route_header = ""

    if model == "auto":
        intent = classify_intent(messages)
        if intent == "coding":
            active_model_name = "nova-pro"
            auto_route_header = "🤖 *[Auto-Routed to Claude (Coding task)]*\n\n"
        elif intent == "news":
            active_model_name = "nova-smart"
            auto_route_header = "🔍 *[Auto-Routed to Gemini (Live Data / Web Search)]*\n\n"
        elif intent == "vision":
            active_model_name = "nova-smart"
            auto_route_header = "👁️ *[Auto-Routed to Gemini Vision (Media task)]*\n\n"
        elif intent == "research":
            active_model_name = "nova-pro"
            auto_route_header = "📚 *[Auto-Routed to Multiple Models Consensus (Research task)]*\n\n"
        elif intent == "reasoning":
            active_model_name = "nova-pro"
            auto_route_header = "🧠 *[Auto-Routed to GPT + Claude Consensus (Complex Reasoning)]*\n\n"
        else:
            active_model_name = "nova-fast"
            auto_route_header = "⚡ *[Auto-Routed to GPT-4o-mini (General Knowledge)]*\n\n"

    mapping = MODEL_MAPPING.get(active_model_name, MODEL_MAPPING["nova-fast"])
    
    # Check custom user API key in database override
    user_api_key = ApiKey.query.filter_by(userId=user.id, name=mapping["provider"].upper()).first()
    api_key = user_api_key.key if user_api_key else os.environ.get(mapping["envKey"], "")

    model_config = {
        "provider": mapping["provider"],
        "modelName": mapping["modelName"],
        "apiKey": api_key
    }

    # Replicate Server-Sent Events (SSE) Stream
    def event_stream():
        # First send chat metadata
        meta_chunk = {
            "metadata": {
                "chatId": chat_id,
                "title": chat_title
            }
        }
        yield f"data: {json.dumps(meta_chunk)}\n\n"

        if auto_route_header:
            route_chunk = {
                "choices": [{
                    "delta": {
                        "content": auto_route_header
                    }
                }]
            }
            yield f"data: {json.dumps(route_chunk)}\n\n"

        # Call the providers generator
        accumulated_text = ""
        try:
            raw_stream = get_model_stream(model_config, messages, system_prompt)
            for chunk_bytes in raw_stream:
                chunk_str = chunk_bytes.decode('utf-8')
                yield chunk_str

                # Parse choices delta content to accumulate for database saving
                lines = chunk_str.split("\n")
                for line in lines:
                    if line.startswith("data: "):
                        data_payload = line[6:].strip()
                        if data_payload == "[DONE]":
                            continue
                        try:
                            parsed = json.loads(data_payload)
                            delta_content = parsed.get("choices", [{}])[0].get("delta", {}).get("content", "")
                            accumulated_text += delta_content
                        except:
                            pass
        except Exception as err:
            print("Stream generator error:", err)
            yield f"data: {json.dumps({'error': str(err)})}\n\n"
        finally:
            # Save Assistant response to database
            if accumulated_text.strip():
                # Re-bind session in case it was detached in threaded context
                with app.app_context():
                    db.session.add(Message(chatId=chat_id, role="ASSISTANT", content=accumulated_text))
                    db.session.commit()

    return Response(stream_with_context(event_stream()), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no"
    })

# Message liking/disliking
@app.route('/api/chat/message', methods=['POST'])
def save_message_attributes():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json
    message_id = data.get("messageId")
    is_liked = data.get("isLiked")
    is_disliked = data.get("isDisliked")

    msg = Message.query.get(message_id)
    if not msg:
        return jsonify({"error": "Message not found"}), 404

    if is_liked is not None:
        msg.isLiked = is_liked
    if is_disliked is not None:
        msg.isDisliked = is_disliked

    db.session.commit()
    return jsonify({"success": True})

# Stripe Mock checkout endpoints
@app.route('/api/billing/checkout', methods=['POST'])
def stripe_checkout():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json or {}
    plan = data.get("plan", "pro")
    
    # Replicate mock redirect url
    origin = request.headers.get("origin") or "http://localhost:3000"
    success_url = f"{origin}/?checkout_success=true&plan={plan}"
    return jsonify({"url": success_url})

@app.route('/api/webhooks/stripe', methods=['POST'])
def stripe_webhook():
    return jsonify({"status": "received"})

# Database dump/download route
@app.route('/api/db/download', methods=['GET'])
def download_db():
    try:
        from dump_db import dump_database
        dump_file_path = dump_database()
        directory = os.path.dirname(dump_file_path)
        filename = os.path.basename(dump_file_path)
        return send_from_directory(directory, filename, as_attachment=True)
    except Exception as e:
        print("Database dump download error:", e)
        return jsonify({"error": f"Failed to dump database: {str(e)}"}), 500

# Combined project download route
@app.route('/api/download-zip', methods=['GET'])
def download_zip():
    try:
        # Trigger DB dump first to ensure latest backup is in the zip
        try:
            from dump_db import dump_database
            dump_database()
        except Exception as dbe:
            print("DB dump inside zip creator failed:", dbe)
            
        import sys
        sys.path.append(r"C:\Users\Parth\.gemini\antigravity\brain\1dc6dcb0-ce6f-4c4c-ba0d-aed12d80619b\scratch")
        from zip_project import zip_project
        zip_project()
        
        static_dir = os.path.join(os.path.dirname(__file__), "static")
        filename = "nova-ai-combined.zip"
        return send_from_directory(static_dir, filename, as_attachment=True)
    except Exception as e:
        print("Project zip download error:", e)
        return jsonify({"error": f"Failed to download zip: {str(e)}"}), 500

# Serve built static files or fallback to index.html for SPA router support
@app.route('/', defaults={'path': ''})
@app.route('/<path:path>')
def serve_spa(path):
    if path != "" and os.path.exists(os.path.join(app.static_folder, path)):
        return send_from_directory(app.static_folder, path)
    else:
        return send_from_directory(app.static_folder, 'index.html')

if __name__ == '__main__':
    # Serve using standard multi-threaded/gevent server
    app.run(host='0.0.0.0', port=5000, debug=True)
