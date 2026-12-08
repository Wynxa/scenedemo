from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


SOURCE = Path(r"E:\MasterDegree\学位论文\正文\文献整理_研究现状.docx")
OUTPUT = Path(r"E:\MasterDegree\scenedemo\文献整理_研究现状_三条技术路线.docx")


def set_run_font(run, east_asia, western, size, bold=False):
    run.font.name = western
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor(0, 0, 0)
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), east_asia)
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), western)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), western)


def clear_document_body(doc):
    body = doc._element.body
    for child in list(body):
        if child.tag != qn("w:sectPr"):
            body.remove(child)


def configure_styles(doc):
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor(0, 0, 0)
    normal._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(6)

    for name, size in (("Title", 18), ("Heading 1", 15), ("Heading 2", 13)):
        style = doc.styles[name]
        style.font.name = "Times New Roman"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(0, 0, 0)
        style._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "黑体")
        style.paragraph_format.space_before = Pt(12)
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.keep_with_next = True


def add_body(doc, text, first_line=True):
    p = doc.add_paragraph(style="Normal")
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.line_spacing = 1.5
    p.paragraph_format.space_after = Pt(6)
    if first_line:
        p.paragraph_format.first_line_indent = Pt(22)
    run = p.add_run(text)
    set_run_font(run, "宋体", "Times New Roman", 11)
    return p


def add_reference(doc, number, text):
    p = doc.add_paragraph(style="Normal")
    p.paragraph_format.left_indent = Pt(22)
    p.paragraph_format.first_line_indent = Pt(-22)
    p.paragraph_format.line_spacing = 1.25
    p.paragraph_format.space_after = Pt(4)
    run = p.add_run(f"[{number}] {text}")
    set_run_font(run, "宋体", "Times New Roman", 10.5)


def main():
    doc = Document(SOURCE)
    clear_document_body(doc)
    configure_styles(doc)

    for section in doc.sections:
        section.top_margin = Cm(2.54)
        section.bottom_margin = Cm(2.54)
        section.left_margin = Cm(2.8)
        section.right_margin = Cm(2.8)

    title = doc.add_paragraph(style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_after = Pt(18)
    run = title.add_run("建筑施工安全知识抽取与命名实体识别研究现状")
    set_run_font(run, "黑体", "Times New Roman", 18, True)

    doc.add_heading("一 研究内容与论文第三章的关联", level=1)
    add_body(
        doc,
        "论文第三章面向建筑施工安全规范文本，识别场景、主体、约束、行为、对象等安全规则要素，并进一步形成结构化安全规则。从技术目标看，该任务首先需要在非结构化规范文本中定位不同类型规则要素的边界和类别，因而可形式化为面向施工安全领域的命名实体识别任务；在此基础上，还需要利用要素之间的句法与语义联系完成规则组合。围绕这一目标，现有研究可归纳为三条主要技术路线。",
    )

    doc.add_heading("二 国内外研究现状", level=1)

    doc.add_heading("1 基于本体与知识模型的施工安全知识组织", level=2)
    add_body(
        doc,
        "为实现施工安全知识的共享、复用与自动检查，研究者首先从知识表示角度构建本体、语义网和知识模型。Ding等基于施工图纸开发地铁施工安全风险识别系统，并进一步将本体与语义网技术引入BIM环境，实现施工风险知识的结构化管理。Lu等提出面向自动化施工安全检查的本体知识建模方法；Costa等构建建筑领域知识共享与复用框架；Dong等将知识动力学集成地图用于地铁项目安全风险管理；Zhong等通过本体语义模型支持安全隐患的分类和识别。",
    )
    add_body(
        doc,
        "该路线明确了施工安全知识的概念体系、属性及关联关系，为知识库和知识图谱提供了模式层基础。然而，本体与知识模型通常依赖专家预先定义，主要解决知识如何表示和组织的问题，对非结构化安全文本中的知识要素如何自动获取关注不足。因此，知识表示系统的实际应用仍依赖稳定、准确的前端知识抽取技术。",
    )

    doc.add_heading("2 基于规则 句法模式与传统文本挖掘的信息抽取", level=2)
    add_body(
        doc,
        "信息抽取是将非结构化文本转化为结构化知识的重要手段。Zhang和El-Gohary比较短语结构文法与依存文法在建筑规范信息抽取中的效果，随后结合句法、语义特征和本体概念建立模式匹配规则与冲突消解规则，用于抽取建筑规范中的定量要求和合规规则。Tixier等利用人工词典和语法规则，从非结构化工伤报告中抽取安全前兆、属性和结果。Zhang等将文本分类与基于语法规则的对象短语抽取结合，用于分析施工事故原因及致害物。",
    )
    add_body(
        doc,
        "面向中文施工安全文本，Xu等提出基于词性、依存关系和词长特征的领域知识元素抽取方法，从地铁施工安全事故报告中抽取名词和名词短语形式的领域知识元素，取得87.8%的精确率和93.88%的召回率。相关中文研究还利用本体、线索词、句型、规则库和深度学习模型抽取科技文献中的知识单元。这些工作表明，规则和句法模式能够在缺少大规模标注语料的条件下获得较好的可解释性和抽取效果。",
    )
    add_body(
        doc,
        "但该路线通常依赖人工总结的词典、句法模式或领域规则，对表达方式变化、长距离依赖和隐含语义的适应能力有限。事故文本分类等传统文本挖掘方法的输出粒度也较粗，往往只能给出句子或文档类别，难以准确定位规范条文中的主体、行为、对象和约束边界。需要指出的是，Xu等的领域知识元素抽取属于句法层面的概念短语抽取，与命名实体识别具有相近目标，但其原始方法并未将任务定义为标准的实体序列标注。",
    )

    doc.add_heading("3 基于命名实体识别的安全规则要素抽取", level=2)
    add_body(
        doc,
        "命名实体识别是信息抽取的重要子任务，其目标是在文本中识别实体边界并赋予预定义类型。随着实体概念从人名、地名和组织名扩展到领域知识单元，NER逐渐被用于工程文本信息抽取。Seedah和Leite提出混合NER方法识别货运自然语言查询中的领域实体；Giorgi等研究基于预训练语言模型的端到端NER与关系抽取；余丽等利用Bootstrapping构建标注语料，并通过LSTM-CRF识别研究范畴、研究方法、实验数据和评价指标等细粒度知识元。",
    )
    add_body(
        doc,
        "在建筑工程领域，Moon等利用NER识别道路施工规范中的施工对象、标准值和执行条件，验证了将规范信息抽取建模为实体识别任务的可行性。与规则匹配和文档分类相比，NER能够直接获得细粒度要素的边界和类别，更适合识别建筑施工安全规则中的场景、主体、行为、对象和约束。因此，NER可作为本文安全规则知识获取的核心技术路线。",
    )
    add_body(
        doc,
        "现有工程文本NER研究仍存在局限：一是早期模型主要依赖词向量和循环神经网络，对复杂规范条文的上下文语义理解不足；二是实体常被作为相互独立的标签进行识别，未充分利用主体、行为、对象和约束之间的结构关联；三是实体识别与规则组合通常分阶段完成，容易出现要素边界正确但规则归属错误的问题；四是中文施工安全规范标注语料有限，领域术语、嵌套短语和长句结构进一步增加了识别难度。",
    )

    doc.add_heading("三 现有研究不足与本文切入点", level=1)
    add_body(
        doc,
        "综合三条技术路线可以看出，基于本体与知识模型的方法为安全知识的结构化表示提供了框架，但依赖人工获取知识；基于规则、句法模式和传统文本挖掘的方法具有较强可解释性，但泛化能力和细粒度定位能力有限；基于NER的方法能够直接识别规则要素，却仍缺乏对复杂上下文和要素结构关系的联合建模。现有研究尚未形成从安全规则要素识别到要素关联与规则组合的有效衔接。",
    )
    add_body(
        doc,
        "针对上述不足，本文将建筑施工安全规范中的场景、主体、约束、行为和对象等规则要素识别形式化为领域命名实体识别任务。首先利用预训练语言模型增强规范文本的上下文语义表示，提高领域术语和复杂规则要素的识别能力；随后利用图神经网络建模词语及规则要素之间的句法与语义关联，优化要素识别和组合结果，为建筑施工安全规则的结构化表达与后续知识应用提供基础。",
    )

    doc.add_heading("四 核心参考文献", level=1)
    references = [
        "Ding L Y, Zhong B T, Wu S, et al. Construction risk knowledge management in BIM using ontology and semantic web technology[J]. Safety Science, 2016, 87: 202-213.",
        "Lu Y, Li Q, Zhou Z, et al. Ontology-based knowledge modeling for automated construction safety checking[J]. Safety Science, 2015, 79: 11-18.",
        "Zhong B, Li H, Luo H, et al. Ontology-based semantic modeling of knowledge in construction: classification and identification of hazards implied in images[J]. Journal of Construction Engineering and Management, 2020, 146(4): 04020013.",
        "Zhang J, El-Gohary N. Automated regulatory information extraction from building codes: Leveraging syntactic and semantic information[C]. Construction Research Congress, 2012: 622-632.",
        "Zhang J, El-Gohary N M. Semantic NLP-based information extraction from construction regulatory documents for automated compliance checking[J]. Journal of Computing in Civil Engineering, 2016, 30(2): 04015014.",
        "Tixier A J P, Hallowell M R, Rajagopalan B, et al. Automated content analysis for construction safety: A natural language processing system to extract precursors and outcomes from unstructured injury reports[J]. Automation in Construction, 2016, 62: 45-56.",
        "Zhang F, Fleyeh H, Wang X, et al. Construction site accident analysis using text mining and natural language processing techniques[J]. Automation in Construction, 2019, 99: 238-248.",
        "Xu N, Ma L, Wang L, et al. Extracting domain knowledge elements of construction safety management: Rule-based approach using Chinese natural language processing[J]. Journal of Management in Engineering, 2021, 37(2): 04021001.",
        "Moon S, Lee G, Chi S, et al. Automatic review of construction specifications using natural language processing[C]. ASCE International Conference on Computing in Civil Engineering, 2019: 401-407.",
        "Seedah D P, Leite F. Information extraction for freight-related natural language queries[C]. International Workshop on Computing in Civil Engineering, 2015: 427-435.",
        "Giorgi J, Wang X, Sahar N, et al. End-to-end named entity recognition and relation extraction using pre-trained language models[EB/OL]. arXiv:1912.13415, 2019.",
        "余丽, 钱力, 付常雷, 等. 基于深度学习的文本中细粒度知识元抽取方法研究[J]. 数据分析与知识发现, 2019, 3(1): 38-45.",
    ]
    for i, ref in enumerate(references, 1):
        add_reference(doc, i, ref)

    doc.core_properties.title = "建筑施工安全知识抽取与命名实体识别研究现状"
    doc.core_properties.subject = "基于三条技术路线整理的研究现状"
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    main()
