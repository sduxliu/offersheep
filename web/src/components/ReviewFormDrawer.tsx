import { useLocalizedValidation } from './applicationUiText';
import { localizedModal } from '@/i18n/modal';
import { t, useLocale } from '@/i18n';
import { useEffect, useRef, useState } from 'react';
import { ArrowLeftOutlined } from '@ant-design/icons';
import { Button, Form, Input, Select, Space } from 'antd';
import type { Application } from '@/types/application';
import type { CreateNoteInput, InterviewNote } from '@/types/note';
import type { ScheduleEvent } from '@/types/event';
import { listEvents } from '@/services/events';
import InterviewRecordingPanel from '@/components/InterviewRecordingPanel';
import { mergeDraftField, type RecordingReviewDraft } from '@/services/interviewRecordings';

const MOOD_OPTIONS = [
  { value: 'good', get label() { return t("好"); } },
  { value: 'normal', get label() { return t("一般"); } },
  { value: 'bad', get label() { return t("差"); } },
];

interface Props {
  open: boolean;
  applications: Application[];
  initialApplication?: Application | null;
  note?: InterviewNote | null;
  initialEventID?: number | null;
  saving?: boolean;
  onSubmit: (input: CreateNoteInput) => void;
  onClose: () => void;
}

export default function ReviewFormDrawer({
  open,
  applications,
  initialApplication,
  note,
  initialEventID,
  saving = false,
  onSubmit,
  onClose,
}: Props) {
  useLocale();
  const [form] = Form.useForm<CreateNoteInput>();
  useLocalizedValidation(form);
  const [interviewEvents, setInterviewEvents] = useState<ScheduleEvent[]>([]);
  const eventRequestSequence = useRef(0);
  const editing = !!note;
  const watchedEventId = Form.useWatch('application_event_id', form);
  const watchedApplicationId = Form.useWatch('application_id', form);

  async function loadInterviewEvents(applicationID?: number) {
    const requestSequence = ++eventRequestSequence.current;
    setInterviewEvents([]);
    if (!applicationID) return;
    try {
      const events = await listEvents({ application_id: applicationID, event_type: 'interview' });
      if (requestSequence === eventRequestSequence.current) {
        setInterviewEvents(events.filter((event) => event.event_type === 'interview'));
      }
    } catch {
      if (requestSequence === eventRequestSequence.current) setInterviewEvents([]);
    }
  }

  useEffect(() => {
    if (!open) {
      eventRequestSequence.current += 1;
      return;
    }

    if (note) {
      form.setFieldsValue({
        application_id: note.application_id,
        application_event_id: note.application_event_id ?? undefined,
        company: note.company,
        position: note.position,
        round: note.round,
        date: note.date,
        questions: note.questions,
        self_reflection: note.self_reflection,
        difficulty_points: note.difficulty_points,
        mood: note.mood,
      });
      void loadInterviewEvents(note.application_id);
      return;
    }

    form.resetFields();
    if (initialApplication) {
      form.setFieldsValue({
        application_id: initialApplication.id,
        application_event_id: initialEventID ?? undefined,
        company: initialApplication.company_name,
        position: initialApplication.position_name,
      });
      void loadInterviewEvents(initialApplication.id);
    } else {
      void loadInterviewEvents();
    }
  }, [open, note, initialApplication, initialEventID, form]);

  function handleApplicationChange(appID?: number) {
    const app = applications.find((item) => item.id === appID);

    form.setFieldsValue({
      application_id: appID,
      application_event_id: undefined,
      company: app?.company_name ?? '',
      position: app?.position_name ?? '',
    });
    void loadInterviewEvents(appID);
  }

  function handleFillTranscript(text: string) {
    const existing = String(form.getFieldValue('questions') || '').trim();
    form.setFieldsValue({
      questions: existing ? `${existing}\n\n【录音转写】\n${text}` : text,
    });
  }

  function handleFillDraft(draft: RecordingReviewDraft) {
    const reflection = [draft.summary ? `${t('总结')}：${draft.summary}` : '', draft.self_reflection]
      .filter(Boolean)
      .join('\n');
    form.setFieldsValue({
      questions: mergeDraftField(String(form.getFieldValue('questions') || ''), draft.questions, t('AI 整理的问题')),
      self_reflection: mergeDraftField(String(form.getFieldValue('self_reflection') || ''), reflection, t('AI 复盘')),
      difficulty_points: mergeDraftField(
        String(form.getFieldValue('difficulty_points') || ''), draft.difficulty_points, t('AI 建议补强'),
      ),
    });
  }

  function reviewContext() {
    return {
      company: String(form.getFieldValue('company') || ''),
      position: String(form.getFieldValue('position') || ''),
      round: String(form.getFieldValue('round') || ''),
    };
  }

  function handleSubmit(input: CreateNoteInput) {
    if (!editing) {
      onSubmit(input);
      return;
    }

    const update: CreateNoteInput = {
      ...input,
      application_id: undefined,
      application_event_id: undefined,
    };
    delete update.application_id;
    delete update.application_event_id;

    const eventChanged = input.application_event_id !== note?.application_event_id;
    if (eventChanged && note?.application_event_id != null) {
      update.application_event_id = input.application_event_id ?? null;
      localizedModal('confirm', () => ({
        title: t("解除或更换绑定的面试事件？"),
        content: t("已有 AI 建议将标记为来源已变化。"),
        okText: t("确认"),
        cancelText: t("取消"),
        onOk: () => onSubmit(update),
      }));
      return;
    } else if (eventChanged && input.application_event_id != null) {
      update.application_event_id = input.application_event_id;
    }
    onSubmit(update);
  }

  if (!open) return null;

  return (
    <section aria-label={editing ? t("编辑面试复盘") : t("新建面试复盘")}>
      <div style={{ display: 'grid', gap: 8, marginBottom: 18 }}>
        <Button
          type="link"
          icon={<ArrowLeftOutlined />}
          onClick={onClose}
          style={{ width: 'fit-content', height: 'auto', padding: 0 }}
        >
          {t("返回上一层")}</Button>
        <Space style={{ width: '100%', justifyContent: 'space-between' }} align="center" wrap>
          <h2 style={{ margin: 0 }}>{editing ? t("编辑面试复盘") : t("新建面试复盘")}</h2>
          <Space>
            <Button onClick={onClose}>{t("取消")}</Button>
            <Button type="primary" loading={saving} onClick={() => form.submit()}>
              {t("保存复盘")}</Button>
          </Space>
        </Space>
      </div>
      <Form form={form} layout="vertical" onFinish={handleSubmit}>
        <Form.Item name="application_id" label={t("关联投递")}>
          <Select
            allowClear
            showSearch
            placeholder={t("可选")}
            optionFilterProp="label"
            onChange={handleApplicationChange}
            disabled={editing}
            options={applications.map((app) => ({
              value: app.id,
              label: `${app.company_name} / ${app.position_name}`,
            }))}
          />
        </Form.Item>

        <Form.Item name="application_event_id" label={t("绑定面试事件")}>
          <Select
            allowClear
            disabled={!form.getFieldValue('application_id')}
            placeholder={t("可选，仅支持面试事件")}
            options={interviewEvents.map((event) => ({
              value: event.id,
              label: t("{type} / {date}", { type: event.subtype || t('面试', undefined, 'interview.event'), date: event.scheduled_at }),
            }))}
          />
        </Form.Item>

        <InterviewRecordingPanel
          applicationEventId={watchedEventId ?? null}
          applicationId={watchedApplicationId ?? null}
          onFillTranscript={handleFillTranscript}
          onFillDraft={handleFillDraft}
          getReviewContext={reviewContext}
        />

        <Space style={{ width: '100%' }} align="start" wrap>
          <Form.Item
            name="company"
            label={t("公司")}
            rules={[{ required: true, message: t("请输入公司") }]}
            style={{ flex: '1 1 220px', minWidth: 220 }}
          >
            <Input placeholder={t("公司")} />
          </Form.Item>
          <Form.Item name="position" label={t("岗位")} style={{ flex: '1 1 220px', minWidth: 220 }}>
            <Input placeholder={t("岗位")} />
          </Form.Item>
        </Space>

        <Space style={{ width: '100%' }} align="start" wrap>
          <Form.Item name="round" label={t("轮次")} style={{ flex: '1 1 140px', minWidth: 140 }}>
            <Input placeholder={t("一面")} />
          </Form.Item>
          <Form.Item name="date" label={t("日期")} style={{ flex: '1 1 140px', minWidth: 140 }}>
            <Input placeholder="2026-07-01" />
          </Form.Item>
          <Form.Item name="mood" label={t("心情")} style={{ flex: '1 1 140px', minWidth: 140 }}>
            <Select options={MOOD_OPTIONS.map((option) => ({ ...option }))} allowClear placeholder={t("选择")} />
          </Form.Item>
        </Space>

        <Form.Item name="questions" label={t("面试问题")}>
          <Input.TextArea rows={4} placeholder={t("记录被问到的问题")} />
        </Form.Item>
        <Form.Item name="self_reflection" label={t("自我反思")}>
          <Input.TextArea rows={4} placeholder={t("表现如何，哪里可以改进")} />
        </Form.Item>
        <Form.Item name="difficulty_points" label={t("难点/薄弱点")}>
          <Input.TextArea rows={4} placeholder={t("哪些知识点没答好")} />
        </Form.Item>
      </Form>
    </section>
  );
}
