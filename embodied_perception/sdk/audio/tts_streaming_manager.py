"""
TTS 流式管理器 - 管理合成队列、播放队列、会话
"""

import asyncio
import time
from typing import Optional
from embodied_perception.common.utils.colored_logger import ColoredLogger


logger = ColoredLogger.get_logger(__name__)


class TTSStreamingManager:

    def __init__(self, audio_client, audio_manager):
        self.audio_client = audio_client
        self.audio_manager = audio_manager

        self.current_session_id = 0

        self.sentence_queue = None
        self.audio_buffer_queue = None
        self.synthesis_task: Optional[asyncio.Task] = None
        self.playback_task: Optional[asyncio.Task] = None
        self.is_running = True

        self.session_stream_complete = {}
        self.session_last_text_time = {}

    def _ensure_queues_initialized(self):
        """确保队列在正确的事件循环中初始化"""
        if self.sentence_queue is None:
            self.sentence_queue = asyncio.Queue()
        if self.audio_buffer_queue is None:
            self.audio_buffer_queue = asyncio.Queue()

    async def _synthesis_queue_worker(self):
        while self.is_running:
            try:
                text, session_id = await self.sentence_queue.get()

                if session_id != self.current_session_id:
                    logger.info(f"会话已过期，跳过: {session_id} != {self.current_session_id}")
                    self.sentence_queue.task_done()
                    continue

                audio_chunks = await self._synthesize_sentence_async(text, session_id)
                if audio_chunks:
                    await self.audio_buffer_queue.put((audio_chunks, session_id))
                self.sentence_queue.task_done()

            except asyncio.CancelledError:
                while not self.sentence_queue.empty():
                    try:
                        self.sentence_queue.get_nowait()
                        self.sentence_queue.task_done()
                    except asyncio.QueueEmpty:
                        break
                break
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"❌ TTS合成失败: {e}")
                self.sentence_queue.task_done()

    async def _playback_queue_worker(self):
        while self.is_running:
            try:
                audio_chunks, session_id = await self.audio_buffer_queue.get()

                if session_id != self.current_session_id:
                    self.audio_buffer_queue.task_done()
                    continue

                await self._play_audio_chunks_async(audio_chunks, session_id)
                self.audio_buffer_queue.task_done()

            except asyncio.CancelledError:
                while not self.audio_buffer_queue.empty():
                    try:
                        self.audio_buffer_queue.get_nowait()
                        self.audio_buffer_queue.task_done()
                    except asyncio.QueueEmpty:
                        break
                break
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"❌ 音频播放失败: {e}")
                self.audio_buffer_queue.task_done()

    async def _synthesize_sentence_async(self, text: str, session_id: int) -> list:
        if not self.audio_client or not self.audio_manager:
            return []

        try:
            audio_chunks = []
            def audio_callback(audio_data: bytes):
                audio_chunks.append((audio_data, 24000))

            loop = asyncio.get_running_loop()
            await loop.run_in_executor(
                None,
                self.audio_client.tts_infer,
                text,
                audio_callback
            )
            return audio_chunks

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"❌ TTS合成失败: {e}")
            return []

    async def _play_audio_chunks_async(self, audio_chunks: list, session_id: int):
        if not self.audio_manager:
            return

        try:
            for i, (audio_data, sample_rate) in enumerate(audio_chunks):
                if session_id != self.current_session_id:
                    break

                loop = asyncio.get_running_loop()
                await loop.run_in_executor(
                    None,
                    self.audio_manager.play,
                    audio_data,
                    sample_rate
                )

                if session_id != self.current_session_id:
                    break

                if i == len(audio_chunks) - 1:
                    if self.audio_buffer_queue.empty() and self.sentence_queue.empty():
                        await asyncio.sleep(0.1)
                        if self.audio_buffer_queue.empty() and self.sentence_queue.empty():
                            self.session_stream_complete[session_id] = True
                            self.audio_manager.set_playback_finished()
                            logger.info(f"🎉 Session {session_id} 播放完成")
                    else:
                        last_text_time = self.session_last_text_time.get(session_id, 0)
                        if time.time() - last_text_time > 60:
                            if self.audio_buffer_queue.empty() and self.sentence_queue.empty():
                                await asyncio.sleep(0.1)
                                if self.audio_buffer_queue.empty() and self.sentence_queue.empty():
                                    self.session_stream_complete[session_id] = True
                                    self.audio_manager.set_playback_finished()
                                    logger.warning(f"⏱️ Session {session_id} 超时自动结束（60秒未收到新文本）")

        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"❌ 音频播放失败: {e}")

    def start_session(self) -> int:
        self.is_running = True
        self.current_session_id += 1
        session_id = self.current_session_id

        self.session_stream_complete[session_id] = False
        self.session_last_text_time[session_id] = time.time()

        if len(self.session_stream_complete) > 10:
            old_sessions = sorted(self.session_stream_complete.keys())[:-10]
            for old_session in old_sessions:
                self.session_stream_complete.pop(old_session, None)
                self.session_last_text_time.pop(old_session, None)
                logger.debug(f"🧹 清理旧 session 记录: {old_session}")

        self.audio_manager.start_session()
        logger.info(f"🚀 TTS会话开始: {session_id}")

        self._ensure_queues_initialized()

        if self.synthesis_task is None or self.synthesis_task.done():
            try:
                self.synthesis_task = asyncio.create_task(self._synthesis_queue_worker())
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"❌ 启动合成队列失败: {e}")

        if self.playback_task is None or self.playback_task.done():
            try:
                self.playback_task = asyncio.create_task(self._playback_queue_worker())
            except Exception as e:  # pylint: disable=broad-except
                logger.error(f"❌ 启动播放队列失败: {e}")

        return session_id

    def get_current_session_id(self) -> int:
        return self.current_session_id

    def mark_stream_complete(self, session_id: int):
        """标记指定 session 的流已完成（仅记录，实际完成由播放逻辑控制）"""
        logger.info(f"📝 Session {session_id} 收到 Stream_Complete 标记")

    def is_session_complete(self, session_id: int) -> bool:
        """检查指定 session 是否已标记为完成"""
        return self.session_stream_complete.get(session_id, False)

    def submit_sentence(self, text: str, session_id: int):
        if not text or not text.strip():
            return

        self._ensure_queues_initialized()

        self.session_last_text_time[session_id] = time.time()

        logger.info(f"🔉 [TTS] {text} (Session: {session_id})")
        try:
            self.sentence_queue.put_nowait((text, session_id))
        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"❌ 提交TTS失败: {e}")

    def submit_sentences_batch(self, text_list: list) -> int:
        if not text_list:
            return self.current_session_id

        session_id = self.start_session()
        for text in text_list:
            if text and text.strip():
                self._ensure_queues_initialized()
                self.sentence_queue.put_nowait((text, session_id))
        return session_id

    async def stop_async(self):
        logger.info("🛑 停止TTS")
        self.is_running = False

        if self.synthesis_task and not self.synthesis_task.done():
            self.synthesis_task.cancel()
            try:
                await self.synthesis_task
            except asyncio.CancelledError:
                pass
            self.synthesis_task = None

        if self.playback_task and not self.playback_task.done():
            self.playback_task.cancel()
            try:
                await self.playback_task
            except asyncio.CancelledError:
                pass
            self.playback_task = None

        if self.audio_manager:
            self.audio_manager.stop()

        self.session_stream_complete.clear()
        self.session_last_text_time.clear()

    def stop(self):
        self.is_running = False
        if self.synthesis_task and not self.synthesis_task.done():
            self.synthesis_task.cancel()
        if self.playback_task and not self.playback_task.done():
            self.playback_task.cancel()
        if self.audio_manager:
            self.audio_manager.stop()

    def is_playing(self) -> bool:
        return self.audio_manager.is_playing() if self.audio_manager else False

    def cleanup(self):
        self.stop()
        self.sentence_queue = None
        self.audio_buffer_queue = None
        self.synthesis_task = None
        self.playback_task = None
        self.session_stream_complete.clear()
        self.session_last_text_time.clear()
