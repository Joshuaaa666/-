#!/bin/bash

# Fluent Bit 日志代理入口脚本
# 这是用户应该使用的主要入口点

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
START_SCRIPT="$SCRIPT_DIR/start_fluent_bit.sh"

# 全局变量
LOG_AGENT_HOME="/data/roboticsx/log_agent"
LOG_FILE=""

# 更新LOG_FILE路径
update_log_file() {
    LOG_FILE="$LOG_AGENT_HOME/log/fluent-bit.log"
}

# 初始化LOG_FILE路径
update_log_file

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 打印函数
print_status() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

print_info() {
    echo -e "${BLUE}[DEBUG]${NC} $1"
}

# 获取Fluent Bit进程ID
get_fluent_bit_pid() {
    pgrep -f "fluent-bit.*fluent-bit-runtime" | head -1
}

# 检查Fluent Bit是否运行
is_fluent_bit_running() {
    local pid=$(get_fluent_bit_pid)
    [[ -n "$pid" ]]
}

# 显示状态
show_status() {
    echo "Fluent Bit 状态检查"
    echo "==================="
    
    if is_fluent_bit_running; then
        local pid=$(get_fluent_bit_pid)
        print_status "✓ Fluent Bit 正在运行 (PID: $pid)"
        
        # 显示进程信息
        echo ""
        echo "进程详情:"
        ps -p "$pid" -o pid,ppid,cmd,etime,pcpu,pmem --no-headers 2>/dev/null | while read line; do
            echo "  $line"
        done
        
        # 显示配置文件信息
        echo ""
        echo "配置文件信息:"
        # 从进程命令行中提取配置文件路径
        local config_path=$(ps -p "$pid" -o cmd --no-headers 2>/dev/null | grep -o '\-c [^ ]*' | awk '{print $2}')
        if [[ -n "$config_path" && -f "$config_path" ]]; then
            echo "  当前配置: $config_path"
            echo "  文件大小: $(stat -c %s "$config_path" 2>/dev/null || echo "未知") 字节"
            echo "  最后修改: $(stat -c %y "$config_path" 2>/dev/null || echo "未知")"
        else
            echo "  无法获取配置文件路径"
        fi
        
        # 显示模板配置文件
        local template_config="$LOG_AGENT_HOME/../config/fluent-bit.conf"
        if [[ -f "$template_config" ]]; then
            echo "  模板配置: $template_config"
        fi
        
        # 显示日志文件信息
        if [[ -f "$LOG_FILE" ]]; then
            echo ""
            echo "日志文件: $LOG_FILE"
            echo "文件大小: $(du -h "$LOG_FILE" 2>/dev/null | cut -f1 || echo "未知")"
            echo "最后修改: $(stat -c %y "$LOG_FILE" 2>/dev/null || echo "未知")"
        fi
        
        # 生成状态文件（用于远程监控）
        generate_status_file "running"
    else
        print_error "✗ Fluent Bit 未运行"
        
        # 生成状态文件（用于远程监控）
        generate_status_file "stopped"
        
        # 显示最近的错误信息
        if [[ -f "$LOG_FILE" ]]; then
            echo ""
            echo "最近的错误日志:"
            tail -20 "$LOG_FILE" | grep -i "error\|fail" | tail -5 || echo "  (无错误日志)"
        fi
    fi
    
    # 显示状态文件位置
    local status_file="$LOG_AGENT_HOME/status/agent_status.json"
    if [[ -f "$status_file" ]]; then
        echo ""
        echo "状态文件: $status_file"
        echo "查看命令: cat $status_file"
    fi
}

# 生成状态文件
generate_status_file() {
    local status="${1:-unknown}"
    local status_file="$LOG_AGENT_HOME/status/agent_status.json"
    local timestamp=$(date -Iseconds)
    local pid=$(get_fluent_bit_pid)
    
    mkdir -p "$LOG_AGENT_HOME/status"
    
    # 获取最近的错误
    local last_error=""
    if [[ -f "$LOG_FILE" ]]; then
        last_error=$(tail -100 "$LOG_FILE" | grep -i "error\|fail" | tail -1 | sed 's/"/\\"/g' || echo "")
    fi
    
    # 获取存储使用情况
    local storage_usage="unknown"
    if [[ -d "$LOG_AGENT_HOME/storage" ]]; then
        storage_usage=$(du -sh "$LOG_AGENT_HOME/storage" 2>/dev/null | cut -f1 || echo "unknown")
    fi
    
    cat > "$status_file" << EOF
{
  "status": "$status",
  "timestamp": "$timestamp",
  "pid": ${pid:-null},
  "log_agent_home": "$LOG_AGENT_HOME",
  "log_file": "$LOG_FILE",
  "storage_usage": "$storage_usage",
  "last_error": "$last_error",
  "uptime": "$(ps -p "$pid" -o etime= 2>/dev/null | xargs || echo "N/A")"
}
EOF
    
    chmod 644 "$status_file"
}

# 停止Fluent Bit
stop_fluent_bit() {
    echo "停止 Fluent Bit..."
    
    if ! is_fluent_bit_running; then
        print_warning "Fluent Bit 未运行"
        return 0
    fi
    
    local pid=$(get_fluent_bit_pid)
    print_info "发送 TERM 信号到进程 $pid"
    
    # 尝试优雅停止
    kill -TERM "$pid" 2>/dev/null || {
        print_warning "无法发送TERM信号，尝试KILL信号"
        kill -KILL "$pid" 2>/dev/null || {
            print_error "无法停止进程"
            return 1
        }
    }
    
    # 等待进程停止
    local count=0
    while is_fluent_bit_running && [[ $count -lt 10 ]]; do
        sleep 1
        ((count++))
        echo -n "."
    done
    echo ""
    
    if is_fluent_bit_running; then
        print_warning "优雅停止失败，强制终止..."
        kill -KILL "$pid" 2>/dev/null || true
        sleep 2
    fi
    
    # 再次检查进程是否真的停止了
    sleep 1
    if is_fluent_bit_running; then
        print_error "无法停止 Fluent Bit 进程"
        return 1
    fi
    
    print_status "✓ Fluent Bit 已停止"
    return 0
}

# 启动Fluent Bit
start_fluent_bit() {
    echo "启动 Fluent Bit..."
    
    # 解析参数并更新LOG_AGENT_HOME
    if [[ ${#@} -gt 3 ]]; then
        LOG_AGENT_HOME="${4}"
    fi
    update_log_file
    
    # 先检查是否已经运行
    if is_fluent_bit_running; then
        print_warning "Fluent Bit 已在运行"
        return 0
    fi
    
    # 清理旧的配置文件
    cleanup_configs
    
    if [[ ! -x "$START_SCRIPT" ]]; then
        print_error "启动脚本不存在或不可执行: $START_SCRIPT"
        return 1
    fi
    
    # 传递所有参数给启动脚本
    "$START_SCRIPT" start "$@"
    
    # 检查启动是否成功
    sleep 3
    if is_fluent_bit_running; then
        local pid=$(get_fluent_bit_pid)
        print_status "✓ Fluent Bit 启动成功 (PID: $pid)"
        return 0
    else
        print_error "✗ Fluent Bit 启动失败"
        if [[ -f "$LOG_FILE" ]]; then
            print_error "检查日志: tail -20 $LOG_FILE"
        fi
        return 1
    fi
}

# 重启Fluent Bit
restart_fluent_bit() {
    echo "重启 Fluent Bit..."
    echo "=================="
    
    # 解析参数并更新LOG_AGENT_HOME
    if [[ ${#@} -gt 3 ]]; then
        LOG_AGENT_HOME="${4}"
    fi
    update_log_file
    
    # 停止现有进程
    print_info "1. 停止现有进程..."
    pkill -f "fluent-bit.*fluent-bit-runtime" 2>/dev/null
    
    # 等待进程完全停止
    sleep 3
    
    # 确认进程已停止
    if pgrep -f "fluent-bit.*fluent-bit-runtime" > /dev/null; then
        print_warning "强制终止残留进程..."
        pkill -9 -f "fluent-bit.*fluent-bit-runtime" 2>/dev/null
        sleep 2
    fi
    
    # 清理临时文件
    print_info "2. 清理临时文件..."
    rm -f "$LOG_AGENT_HOME/etc/fluent-bit-runtime-*.conf" "$LOG_AGENT_HOME/etc/fluent-bit-parsers-*.conf"
    
    echo ""
    
    # 启动
    if ! start_fluent_bit "$@"; then
        return 1
    fi
    
    echo ""
    print_status "✓ Fluent Bit 重启完成"
}

# 初始化环境
init_environment() {
    echo "初始化 Fluent Bit 环境..."
    
    if [[ ! -x "$START_SCRIPT" ]]; then
        print_error "启动脚本不存在: $START_SCRIPT"
        return 1
    fi
    
    "$START_SCRIPT" init
}

# 查看日志
view_logs() {
    if [[ ! -f "$LOG_FILE" ]]; then
        print_error "日志文件不存在: $LOG_FILE"
        return 1
    fi
    
    case "${1:-tail}" in
        "tail"|"follow")
            echo "实时查看日志 (Ctrl+C 退出):"
            tail -f "$LOG_FILE"
            ;;
        "head")
            echo "查看日志开头:"
            head -50 "$LOG_FILE"
            ;;
        "error")
            echo "查看错误日志:"
            grep -i "error\|fail\|exception" "$LOG_FILE" | tail -20
            ;;
        "warn")
            echo "查看警告日志:"
            grep -i "warn\|warning" "$LOG_FILE" | tail -20
            ;;
        *)
            echo "查看最近日志:"
            tail -50 "$LOG_FILE"
            ;;
    esac
}

# 清理配置文件
cleanup_configs() {
    echo "清理配置文件..."
    
    local cleaned_count=0
    
    # 清理所有 runtime 配置文件
    for file in "$LOG_AGENT_HOME/etc/fluent-bit-runtime-"*.conf; do
        if [[ -f "$file" ]]; then
            rm -f "$file"
            ((cleaned_count++))
            print_debug "已删除: $file"
        fi
    done 2>/dev/null || true
    
    # 清理所有 parsers 配置文件
    for file in "$LOG_AGENT_HOME/etc/fluent-bit-parsers-"*.conf; do
        if [[ -f "$file" ]]; then
            rm -f "$file"
            ((cleaned_count++))
            print_debug "已删除: $file"
        fi
    done 2>/dev/null || true
    
    if [[ $cleaned_count -gt 0 ]]; then
        print_info "已清理 $cleaned_count 个配置文件"
    else
        print_info "没有找到需要清理的配置文件"
    fi
}

# 清理存储文件
cleanup_storage() {
    echo "清理存储和数据库文件..."
    echo "========================"
    
    # 更新LOG_AGENT_HOME路径
    if [[ ${#@} -gt 0 ]]; then
        LOG_AGENT_HOME="${1}"
    fi
    update_log_file
    
    local storage_path="$LOG_AGENT_HOME/storage"
    local snapshot_path="$LOG_AGENT_HOME/snapshot"
    
    # 检查是否有文件需要清理
    local has_files=false
    if [[ -d "$storage_path" ]] && [[ -n "$(ls -A "$storage_path" 2>/dev/null)" ]]; then
        has_files=true
    fi
    if [[ -d "$snapshot_path" ]] && [[ -n "$(ls -A "$snapshot_path"/*.db 2>/dev/null)" ]]; then
        has_files=true
    fi
    
    if [[ "$has_files" == "false" ]]; then
        print_info "没有找到需要清理的存储文件"
        return 0
    fi
    
    # 显示将要清理的文件
    print_info "将要清理以下文件:"
    if [[ -d "$storage_path" ]]; then
        echo "  存储文件:"
        find "$storage_path" -type f -name "*.flb" 2>/dev/null | head -10 | while read file; do
            echo "    - $file"
        done
    fi
    if [[ -d "$snapshot_path" ]]; then
        echo "  数据库文件:"
        find "$snapshot_path" -type f -name "*.db*" 2>/dev/null | while read file; do
            echo "    - $file"
        done
    fi
    
    # 确认清理
    echo ""
    read -p "确定要清理这些文件吗? (y/N): " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        print_info "操作已取消"
        return 0
    fi
    
    # 创建备份
    local backup_path="$LOG_AGENT_HOME/storage_backup_$(date +%Y%m%d_%H%M%S)"
    print_info "创建备份到: $backup_path"
    mkdir -p "$backup_path"
    
    if [[ -d "$storage_path" ]]; then
        cp -r "$storage_path" "$backup_path/storage" 2>/dev/null || true
    fi
    if [[ -d "$snapshot_path" ]]; then
        cp -r "$snapshot_path" "$backup_path/snapshot" 2>/dev/null || true
    fi
    
    # 清理文件
    print_info "清理存储文件..."
    if [[ -d "$storage_path" ]]; then
        rm -rf "$storage_path"/*
    fi
    
    print_info "清理数据库文件..."
    if [[ -d "$snapshot_path" ]]; then
        rm -f "$snapshot_path"/*.db "$snapshot_path"/*.db-wal "$snapshot_path"/*.db-shm
    fi
    
    print_status "✓ 清理完成"
    print_warning "注意: 重新启动后将从当前位置开始采集日志"
    print_info "备份位置: $backup_path"
}

# 显示帮助
show_help() {
    echo "Fluent Bit 日志代理工具"
    echo "======================"
    echo ""
    echo "这是日志代理的主要入口脚本，请使用此脚本管理 Fluent Bit 服务"
    echo ""
    echo "用法: $0 <命令> [参数]"
    echo ""
    echo "命令:"
    echo "  start [robot_id] [access_token] [log_path] [log_agent_home]  启动日志代理"
    echo "  stop                                                         停止日志代理"
    echo "  restart [robot_id] [access_token] [log_path] [log_agent_home] 重启日志代理"
    echo "  status                                                       显示运行状态"
    echo "  init                                                         初始化环境"
    echo "  logs [tail|head|error|warn]                                  查看日志"
    echo "  cleanup                                                      清理配置文件"
    echo "  clean-storage [log_agent_home]                               清理存储和数据库文件（修复损坏）"
    echo "  help                                                         显示此帮助"
    echo ""
    echo "示例:"
    echo "  $0 start robot_001 your-token"
    echo "  $0 start robot_001 your-token /data/roboticsx/log /data/roboticsx/log_agent"
    echo "  $0 restart"
    echo "  $0 logs tail"
    echo "  $0 status"
    echo "  $0 cleanup"
    echo "  $0 clean-storage                    # 修复启动错误"
    echo ""
    echo "故障排查:"
    echo "  如果遇到 'storage format error'，执行: $0 clean-storage"
    echo ""
    echo "注意: 请使用此脚本而不是直接调用 start_fluent_bit.sh"
}

# 主函数
main() {
    case "${1:-help}" in
        "start")
            shift
            start_fluent_bit "$@"
            ;;
        "stop")
            stop_fluent_bit
            ;;
        "restart")
            shift
            restart_fluent_bit "$@"
            ;;
        "status")
            show_status
            ;;
        "init")
            init_environment
            ;;
        "logs")
            shift
            view_logs "$@"
            ;;
        "cleanup")
            cleanup_configs
            ;;
        "clean-storage")
            shift
            cleanup_storage "$@"
            ;;
        "help"|"-h"|"--help")
            show_help
            ;;
        *)
            print_error "未知命令: $1"
            echo ""
            show_help
            exit 1
            ;;
    esac
}

# 运行主函数
main "$@"
