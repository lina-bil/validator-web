from flask import Flask, render_template, request
import json
import re

app = Flask(__name__)

def validate_card(data, filename="Файл"):
    errors = []
    warnings = []

    if 'cards' not in data or not isinstance(data['cards'], list):
        errors.append("❌ Критическая ошибка: в файле нет массива 'cards' (или он пустой).")
        return errors, warnings

    for card_idx, card_item in enumerate(data['cards']):
        card_prefix = f"[Карточка #{card_idx + 1}]"
        
        if 'card' not in card_item:
            errors.append(f"❌ {card_prefix}: Отсутствует обязательный объект 'card'.")
            continue
            
        card = card_item['card']
        if 'markup' not in card:
            errors.append(f"❌ {card_prefix}: Отсутствует объект 'markup'.")
            continue

        markup = card['markup']
        layout = markup.get('layout', [])
        checks = markup.get('checks', {})
        answers = markup.get('answers', {})

        if not layout:
            errors.append(f"❌ {card_prefix}: Массив 'layout' пуст. Карточка не отобразится.")
        if not answers and card.get('type') == 'practice':
            errors.append(f"❌ {card_prefix}: Карточка типа 'practice', но блок 'answers' пуст.")

        for block_idx, block in enumerate(layout):
            if block.get('kind') == 'text':
                text = block.get('content', {}).get('text', '')
                if '**' in text and '{medium}' not in text:
                    warnings.append(f"⚠️ {card_prefix}: В тексте найдено **...** (блок {block_idx+1}). В промте используется {{medium}}...{{\\medium}}.")
                if block.get('content', {}).get('options', {}).get('style') == 'instruction':
                    if text.strip().endswith('.'):
                        warnings.append(f"⚠️ {card_prefix}: В инструкции (блок {block_idx+1}) есть точка в конце. По правилам точки в инструкциях не ставятся.")

            elif block.get('kind') == 'marker':
                mid = block.get('content', {}).get('id')
                mtype = block.get('content', {}).get('type')
                
                if mid is None:
                    errors.append(f"❌ {card_prefix}: У маркера (блок {block_idx+1}) отсутствует 'id'.")
                    continue
                
                mid_str = str(mid)
                marker_prefix = f"{card_prefix} Маркер {mid} ({mtype})"
                options = block.get('content', {}).get('options', {})
                inputs = options.get('inputs', {})

                if mtype == 'inline' and inputs:
                    has_bg = block.get('background', {}).get('enable') is True
                    if not has_bg:
                        warnings.append(f"⚠️ {marker_prefix}: Нет подложки (background). Рекомендуется добавить background с классом 'padding-16'.")
                    else:
                        classes = block.get('background', {}).get('customClasses', [])
                        if 'padding-16' not in classes and 'padding-w16-h24' not in classes:
                            warnings.append(f"⚠️ {marker_prefix}: У подложки нет отступов (padding-16 или padding-w16-h24).")

                if mtype in ('dragimage', 'macaroni'):
                    if 'mobile_settings' not in markup:
                        errors.append(f"❌ {marker_prefix}: Для этой механики обязательно нужен 'mobile_settings': {{'adapted': true}}.")
                    if mtype == 'dragimage':
                        if 'fields' not in options or 'choices' not in options:
                            errors.append(f"❌ {marker_prefix}: Отсутствуют 'fields' или 'choices'.")
                        if mid_str in checks:
                            check_str = str(checks[mid_str])
                            if 'FIELD' in check_str:
                                errors.append(f"❌ {marker_prefix}: В 'checks' используется тип 'FIELD'. Для dragimage используется 'INPUT'.")
                        if mid_str in answers and not isinstance(answers[mid_str], dict):
                            errors.append(f"❌ {marker_prefix}: В 'answers' для dragimage должен быть объект (например {{\"1\": 1}}).")

                for inp_id, inp in inputs.items():
                    itype = inp.get('type')
                    if itype == 'choice':
                        if inp.get('options', {}).get('virtual_keyboard') is not False:
                            errors.append(f"❌ {marker_prefix}, инпут {inp_id}: Для 'choice' нужно 'virtual_keyboard': false.")
                        if not inp.get('options', {}).get('choices'):
                            errors.append(f"❌ {marker_prefix}, инпут {inp_id}: Пустой массив 'choices'.")
                    
                    elif itype == 'field':
                        tc = inp.get('options', {}).get('type_content')
                        if tc not in ('number', 'text', 'spaceless'):
                            errors.append(f"❌ {marker_prefix}, инпут {inp_id}: type_content должен быть 'number', 'text' или 'spaceless' (сейчас '{tc}').")
                        if mid_str in answers and inp_id in answers[mid_str]:
                            ans_val = answers[mid_str][inp_id]
                            if isinstance(ans_val, list) and ans_val:
                                if ',' in str(ans_val[0]) and tc != 'text':
                                    errors.append(f"❌ {marker_prefix}, инпут {inp_id}: Для дробного числа (с запятой) нужен type_content: 'text'.")

                if inputs:
                    if mid_str not in answers:
                        errors.append(f"❌ {marker_prefix}: Есть поля ввода, но маркер отсутствует в 'answers'.")
                    if mid_str not in checks:
                        errors.append(f"❌ {marker_prefix}: Есть поля ввода, но маркер отсутствует в 'checks'.")
                    
                    if mid_str in answers and mid_str in checks:
                        c_keys = set(checks[mid_str].keys()) if isinstance(checks[mid_str], dict) else set()
                        a_keys = set(answers[mid_str].keys()) if isinstance(answers[mid_str], dict) else set()
                        if isinstance(answers[mid_str], dict):
                            if c_keys != a_keys:
                                errors.append(f"❌ {marker_prefix}: Ключи в 'checks' {c_keys} не совпадают с ключами в 'answers' {a_keys}.")
                            for k, v in answers[mid_str].items():
                                if v is None or v == "" or v == []:
                                    errors.append(f"❌ {marker_prefix}, ключ {k}: Пустое значение в 'answers' (возможно, забыли вписать ответ).")

        if 'sub_cards' in card_item and isinstance(card_item['sub_cards'], list):
            for sub_idx, sub in enumerate(card_item['sub_cards']):
                if 'markup' not in sub:
                    errors.append(f"❌ {card_prefix} Сабкарта #{sub_idx+1}: Отсутствует 'markup'.")
                    continue
                sub_answers = sub['markup'].get('answers', {})
                if not sub_answers:
                    errors.append(f"❌ {card_prefix} Сабкарта #{sub_idx+1}: Блок 'answers' пуст.")

    return errors, warnings

@app.route('/', methods=['GET', 'POST'])
def index():
    errors = None
    warnings = None
    if request.method == 'POST':
        file = request.files.get('json_file')
        if not file:
            errors = ["❌ Файл не загружен"]
        else:
            try:
                content = file.read().decode('utf-8')
                data = json.loads(content)
                errors, warnings = validate_card(data, file.filename)
            except json.JSONDecodeError as e:
                errors = [f"❌ Критическая ошибка JSON (возможно, файл обрезан или сломаны скобки): {e.msg} (строка {e.lineno}, колонка {e.colno})"]
            except Exception as e:
                errors = [f"❌ Неизвестная ошибка при чтении: {e}"]
                
    return render_template('index.html', errors=errors, warnings=warnings)

if __name__ == '__main__':
    import os
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)