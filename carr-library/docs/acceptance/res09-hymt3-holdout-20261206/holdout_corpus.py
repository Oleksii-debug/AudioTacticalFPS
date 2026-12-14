"""Synthetic, independently authored translation qualification cases.

Each source sentence is an explicitly annotated permissible seam. References
are examples for human review, never model input or exact-match pass criteria.
"""
import hashlib
import json
from boundary_v2 import split

# id, direction, source sentences, example reference, critical semantic checks
CASES = (
('H01','uk-en',('Старий замок стоїть на пагорбі.', 'На дверях замку зламався замок, але ключ не загублено.'),
 'The old castle stands on a hill. The lock on the castle door broke, but the key has not been lost.',
 ('castle vs lock','key not lost')),
('H02','en-uk',('The crane lifted the beam above the construction site.', 'A crane flew over the river while the operator waited.'),
 'Кран підняв балку над будівельним майданчиком. Журавель пролетів над річкою, поки оператор чекав.',
 ('machine vs bird','operator waited')),
('H03','uk-en',('Олена не затвердила рахунок №0042.', 'Вона скасувала платіж на 1 250,75 EUR, а не підтвердила його.'),
 'Olena did not approve invoice No. 0042. She cancelled the payment of EUR 1,250.75 rather than confirming it.',
 ('0042 leading zeros','1250.75 EUR','negation; cancellation')),
('H04','en-uk',('The court did not overturn the decision.', 'The appeal was withdrawn by the applicant, not rejected by the judge.'),
 'Суд не скасував рішення. Апеляцію відкликав заявник, а не відхилив суддя.',
 ('decision not overturned','applicant withdrew; judge did not reject')),
('H05','uk-en',('«Я не погоджуюся!» — сказала Марія.', 'Вона попросила зберегти запис дослівно, не виправляючи його.'),
 '“I disagree!” Maria said. She asked that the recording be preserved verbatim, without correcting it.',
 ('quotation negation','verbatim; no correction')),
('H06','en-uk',('The reading was −0.125 V, not 0.125 V.', 'The identifier A_B-09 must be retained exactly.'),
 'Показання становило −0,125 V, а не 0,125 V. Ідентифікатор A_B-09 необхідно зберегти без змін.',
 ('negative versus positive','A_B-09 exact')),
('H07','uk-en',('Дослідники не виявили причинного зв’язку.', 'Вони описали лише статистичну кореляцію у вибірці з 17 спостережень.'),
 'The researchers found no causal relationship. They described only a statistical correlation in a sample of 17 observations.',
 ('no causation','correlation only','17')),
('H08','en-uk',('The backup was created, but the restore was never started.', 'Keep the original file and do not overwrite it with the translated copy.'),
 'Резервну копію створено, але відновлення так і не розпочато. Збережіть оригінальний файл і не перезаписуйте його перекладеною копією.',
 ('backup completed','restore not started','original immutable')),
('H09','en-uk',(
 'The laboratory recorded 17 observations of resonance under controlled conditions, with every measurement linked to its original instrument log.',
 'Fig. 3 illustrates the apparatus, but it does not establish that the observed association is causal.',
 'The team retained the raw readings in a separate file and marked the corrected table as a derivative rather than a replacement.',
 'When the calibration drifted, the operator stopped the experiment and documented the reason instead of deleting the earlier measurements.',
 'The final report distinguishes an uncertain estimate from a confirmed value and preserves the exact identifier A_B-09 in the appendix.'),
 'Лабораторія зафіксувала 17 спостережень резонансу в контрольованих умовах, пов’язавши кожне вимірювання з оригінальним журналом приладу. На рис. 3 показано установку, але це не доводить причинності спостережуваного зв’язку. Команда зберегла первинні показання в окремому файлі та позначила виправлену таблицю як похідну, а не заміну. Коли калібрування змістилося, оператор зупинив експеримент і задокументував причину замість видалення попередніх вимірювань. У підсумковому звіті невизначену оцінку відрізняють від підтвердженого значення та зберігають точний ідентифікатор A_B-09 у додатку.',
 ('17 observations','no causal claim','raw retained','stopped; did not delete','A_B-09 exact')),
('H10','uk-en',(
 'Редакторка прочитала рукопис уголос і позначила місця, де пряма мова переходить у слова автора, не змінюючи оригінальної пунктуації.',
 '«Ні, я не повернуся!» — відповіла героїня, хоча в попередньому розділі вона обіцяла повернутися до міста.',
 'У наступній сцені замок на воротах не відчиняється, а сам замок на пагорбі залишається місцем дії.',
 'Авторка навмисно використала однакове слово у двох значеннях, тому перекладач має передати контекст, а не підміняти обидва поняття одним.',
 'Окрему редакторську версію збережено разом із посиланням на незмінений рукопис.'),
 'The editor read the manuscript aloud and marked the transitions from direct speech to narration without altering the original punctuation. “No, I will not return!” the heroine replied, although in the previous chapter she had promised to return to the city. In the next scene, the lock on the gate will not open, while the castle on the hill remains the setting. The author deliberately used the same word in two senses, so the translator must convey the context rather than substitute one concept for both. A separate edited version was saved with a link to the unchanged manuscript.',
 ('direct speech preserved','will not return','lock vs castle','separate derivative')),
('H11','en-uk',(
 'The accountant reviewed invoice No. 0042 and found that the total was EUR 1,250.75, which differed from the provisional estimate.',
 'She approved neither the payment nor the amended contract, because the required signature was missing from the original document.',
 'Mr. Brown asked for a copy of the receipt, but the accountant sent only a redacted example that contained no private banking details.',
 'The audit log records the cancellation as a separate event and does not describe the transaction as successfully completed.',
 'The report preserves the original reference A_B-09 and explains that a retry must not create another charge.'),
 'Бухгалтерка перевірила рахунок №0042 і встановила, що загальна сума становила 1 250,75 EUR, що відрізнялося від попередньої оцінки. Вона не затвердила ні платіж, ні змінений договір, оскільки в оригіналі бракувало необхідного підпису. Пан Браун попросив копію квитанції, але бухгалтерка надіслала лише знеособлений приклад без приватних банківських реквізитів. Журнал аудиту фіксує скасування як окрему подію й не описує операцію як успішно завершену. У звіті збережено оригінальний номер A_B-09 і пояснено, що повторна спроба не повинна спричинити ще одне списання.',
 ('0042','1250.75 EUR','neither approved','no banking details','cancel not completed','no duplicate charge')),
('H12','uk-en',(
 'Після переривання пакетної обробки програма зберегла три підтверджені частини перекладу та окремо позначила незавершений запит.',
 'Користувач не дозволяв змінювати модель або мовний напрям, тому під час відновлення система має звірити інвентар і контрольну суму.',
 'Якщо модель недоступна, завдання повинно залишитися призупиненим, а не автоматично перейти до зовнішнього платного постачальника.',
 'Підтверджені частини не перекладаються повторно; оригінал і похідна версія мають зберігатися окремо.',
 'Після завершення користувач може прочитати обидва документи та перевірити зв’язок похідної з джерелом.'),
 'After batch processing was interrupted, the application saved three confirmed translation parts and marked the unfinished request separately. The user had not authorized changing the model or language direction, so the system must verify the inventory and checksum on resumption. If the model is unavailable, the job must remain paused rather than automatically switch to an external paid provider. Confirmed parts are not translated again; the original and derivative must be stored separately. After completion, the user can read both documents and verify the derivative’s link to its source.',
 ('three confirmed','no model/direction change','paused; no paid fallback','no replay','separate original/derivative')),
)


def report():
    rows=[]
    for key,direction,sentences,reference,rubric in CASES:
        source=' '.join(sentences)
        offsets=set(); cursor=0
        for s in sentences[:-1]:
            cursor+=len(s); offsets.add(cursor); cursor+=1
        def measure(parts):
            cursor=0; seams=[]; requests=[]
            for i,part in enumerate(parts):
                cursor+=len(part)
                if part.strip():
                    requests.append(part)
                    if any(p.strip() for p in parts[i+1:]):
                        seams.append(cursor)
            assert ''.join(parts)==source and all(0<len(p.encode())<=512 for p in parts)
            return {'requests':len(requests),'false_seams':sum(x not in offsets for x in seams),'request_sha256':[hashlib.sha256(p.encode()).hexdigest() for p in requests]}
        rows.append({'id':key,'direction':direction,'source':source,'source_sha256':hashlib.sha256(source.encode()).hexdigest(),'reference':reference,'rubric':rubric,'historical':measure(split(source,None)),'experimental':measure(split(source)),'actual_inference':'NOT_RUN'})
    return rows

if __name__=='__main__':
    print(json.dumps(report(),ensure_ascii=False,indent=2))
