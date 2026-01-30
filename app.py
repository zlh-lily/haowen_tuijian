from flask import Flask, render_template, request
import requests
import json
from datetime import datetime, timedelta
from config import Config

app = Flask(__name__)
app.config.from_object(Config)

# 缓存 access_token 和过期时间
access_token_cache = {
    'token': None,
    'expires_at': None
}

def get_access_token():
    """获取飞书访问令牌"""
    # 检查缓存是否有效
    if access_token_cache['token'] and access_token_cache['expires_at']:
        if datetime.now() < access_token_cache['expires_at']:
            return access_token_cache['token']
    
    # 获取新的 access_token
    url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    headers = {
        "Content-Type": "application/json; charset=utf-8"
    }
    data = {
        "app_id": app.config['FEISHU_APP_ID'],
        "app_secret": app.config['FEISHU_APP_SECRET']
    }
    
    try:
        response = requests.post(url, headers=headers, json=data)
        response.raise_for_status()
        result = response.json()
        
        if result.get('code') == 0:
            token = result.get('tenant_access_token')
            # 缓存 token，设置过期时间为 1.5 小时（飞书 token 有效期 2 小时）
            access_token_cache['token'] = token
            access_token_cache['expires_at'] = datetime.now() + timedelta(hours=1.5)
            return token
        else:
            print(f"获取 access_token 失败: {result}")
            return None
    except Exception as e:
        print(f"获取 access_token 异常: {e}")
        return None

def get_table_records():
    """从飞书多维表格获取记录"""
    token = get_access_token()
    if not token:
        return []
    
    url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app.config['BASE_ID']}/tables/{app.config['TABLE_ID']}/records"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8"
    }
    
    params = {
        "page_size": 100
    }
    
    try:
        response = requests.get(url, headers=headers, params=params)
        response.raise_for_status()
        result = response.json()
        
        if result.get('code') == 0:
            records = result.get('data', {}).get('items', [])
            return records
        else:
            print(f"获取表格记录失败: {result}")
            return []
    except Exception as e:
        print(f"获取表格记录异常: {e}")
        return []

def parse_record(record):
    """解析单条记录，提取字段值"""
    fields = record.get('fields', {})
    
    def extract_text(value, default=''):
        """将飞书返回的字段值提取为纯文本，兼容字符串/数组/字典"""
        if value is None:
            return default
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            parts = [extract_text(item, '') for item in value]
            parts = [p for p in parts if p]
            return ' '.join(parts) if parts else default
        if isinstance(value, dict):
            # 常见富文本格式下会有 text/value/content 字段
            for key in ('text', 'value', 'content'):
                if key in value:
                    inner = extract_text(value.get(key), '')
                    if inner:
                        return inner
            # 无法识别的结构，降级为 json 字符串，避免模板报错
            try:
                return json.dumps(value, ensure_ascii=False)
            except Exception:
                return default
        return str(value)
    
    def get_field_value(field_name, default=''):
        """获取字段值，保证返回字符串，避免模板切片出错"""
        raw = fields.get(field_name, default)
        text = extract_text(raw, default)
        return text if text is not None else default
    
    # 根据飞书多维表格的字段名提取数据
    # 注意：字段名可能因实际表格而异，需要根据实际情况调整
    article = {
        'id': record.get('record_id'),
        'title': get_field_value('标题', ''),
        'quote': get_field_value('金句输出', ''),
        'comment': get_field_value('黄叔点评', ''),
        'content': get_field_value('概要内容输出', '')
    }
    
    return article

@app.route('/')
def index():
    """首页"""
    records = get_table_records()
    articles = []
    
    for record in records:
        article = parse_record(record)
        if article['title']:  # 只显示有标题的文章
            articles.append(article)
    
    # 按记录 ID 倒序排列（最新的在前）
    articles.reverse()
    
    return render_template('index.html', articles=articles)

@app.route('/detail/<record_id>')
def detail(record_id):
    """文章详情页"""
    records = get_table_records()
    
    for record in records:
        if record.get('record_id') == record_id:
            article = parse_record(record)
            return render_template('detail.html', article=article)
    
    # 如果找不到文章，返回首页
    return render_template('index.html', articles=[], error="文章不存在")

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)

