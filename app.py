from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field
from langchain_core.messages import HumanMessage
from uuid import uuid4
from io import BytesIO
from threading import Lock
import re

PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Discord Guide Agent</title><style>
body{font:16px system-ui;background:#f5f6fa;color:#202332;max-width:780px;margin:36px auto;padding:0 16px}h1{font-size:26px}textarea{box-sizing:border-box;width:100%;min-height:90px;padding:12px;border:1px solid #bbb;border-radius:8px;font:inherit}button{background:#5865f2;color:white;border:0;border-radius:7px;padding:10px 16px;margin:8px 6px 8px 0;cursor:pointer}button:disabled{opacity:.5}article{background:white;border:1px solid #ddd;border-radius:8px;padding:14px;margin:12px 0;white-space:pre-wrap;overflow-wrap:anywhere}img{max-width:100%;max-height:320px;display:block;margin-top:8px}small{color:#555}pre{white-space:pre-wrap}
</style></head><body><h1>Discord Activities Guide</h1><p>Ask about Discord development, current time, diagrams or live service status.</p><textarea id="q" placeholder="Ask a question"></textarea><button id="ask">Ask</button><button id="reset">New chat</button><button id="status">Discord status</button><div id="history"></div><script>
let thread=null;const q=document.getElementById('q'),history=document.getElementById('history'),ask=document.getElementById('ask');
async function send(){const question=q.value.trim();if(!question)return;ask.disabled=true;const a=document.createElement('article');a.textContent='You: '+question+'\n\nWorking...';history.prepend(a);try{const res=await fetch('./chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question,thread})});if(!res.ok)throw Error(await res.text());const data=await res.json();thread=data.thread;a.textContent='You: '+question+'\n\n'+data.answer+'\n\nTools: '+(data.tools.join(', ')||'None');for(const item of data.images){const label=document.createElement('small');label.textContent=item.path+' | similarity: '+item.similarity.toFixed(3);a.append(document.createElement('br'),label);const img=document.createElement('img');img.src='./image/'+item.id;img.alt=item.path;a.append(img);}q.value='';}catch(e){a.textContent='Error: '+e.message;}finally{ask.disabled=false;}}
ask.onclick=send;document.getElementById('reset').onclick=()=>{thread=null;history.textContent='';q.value='';};document.getElementById('status').onclick=()=>{q.value='Is Discord down right now?';send();};
</script></body></html>"""

class ChatInput(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    thread: str | None = Field(default=None, max_length=100)

def create_app(agent, retrieve_images, image_records, load_picture, repo):
    app = FastAPI(title='Discord Guide Agent')
    lock = Lock()

    @app.get('/', response_class=HTMLResponse)
    def home():
        return PAGE

    @app.get('/health')
    def health():
        return {'status': 'ok', 'indexed_images': len(image_records)}

    @app.post('/chat')
    def chat(data: ChatInput):
        thread = data.thread or str(uuid4())
        config = {'configurable': {'thread_id': thread}, 'recursion_limit': 12}
        with lock:
            messages = agent.invoke({'messages': [HumanMessage(data.question)]}, config)['messages']
            start = max(i for i, m in enumerate(messages) if m.type == 'human')
            turn = messages[start:]
            calls = [c for m in turn for c in getattr(m, 'tool_calls', [])]
            images = []
            for c in calls:
                if c['name'] == 'search_discord_docs':
                    query = c['args']['query']
                    if re.search(r'\b(?:screenshot|diagram|illustration|image|picture|visual)s?\b', query.lower()):
                        images = retrieve_images(query)
                        break
        return {'thread': thread, 'answer': turn[-1].content, 'tools': [c['name'] for c in calls], 'images': images}

    @app.get('/image/{index}')
    def image(index: int):
        if not 0 <= index < len(image_records):
            raise HTTPException(status_code=404, detail='Image not found')
        picture = load_picture(repo / image_records[index]['path'])
        picture.thumbnail((900, 900))
        stream = BytesIO()
        picture.save(stream, format='PNG')
        stream.seek(0)
        return StreamingResponse(stream, media_type='image/png')

    return app

if __name__ == '__main__':
    import uvicorn
    from discord_agent import rag_agent, retrieve_images, image_records, load_picture, REPO
    uvicorn.run(create_app(rag_agent, retrieve_images, image_records, load_picture, REPO), host='127.0.0.1', port=8000)
