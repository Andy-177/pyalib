# pyalib.py - 汇编指令虚拟机库
import re
from collections import OrderedDict

class InvalidSpecification(Exception):
    """寄存器规格无效异常"""
    pass

class AlabelError(Exception):
    """标签相关错误异常"""
    pass

def alabel(func):
    """标签装饰器：将函数名作为汇编标签"""
    # 这个装饰器主要用于标记，实际处理在AVM类中进行
    func._is_alabel = True
    return func

class AVM:
    """汇编虚拟机：模拟寄存器、栈和标准汇编指令"""
    
    _valid_sizes = {8, 16, 32, 64}
    
    def __init__(self):
        self.registers = OrderedDict()  # 保持寄存器顺序
        self.memory = bytearray()       # 栈内存
        self.stack_pointer = 0          # 栈指针（指向栈顶）
        self.__stacksize__ = "0KB"      # 默认栈大小
        self._parse_stack_size("0KB")
        self.flags = {                  # 状态标志位
            'ZF': False,  # 零标志
            'CF': False,  # 进位标志
            'OF': False,  # 溢出标志
            'SF': False   # 符号标志
        }
        
        # 程序计数器相关
        self.program_counter = 0        # 程序计数器（指令索引）
        self.instructions = []          # 存储指令序列
        self.labels = {}                # 标签名 -> 指令索引的映射
        self.running = False            # 运行状态
    
    def _parse_stack_size(self, size_str):
        """解析栈大小字符串，如 '1MB', '512KB', '256B'"""
        match = re.match(r'(\d+)(KB|MB|B)$', size_str, re.IGNORECASE)
        if not match:
            raise ValueError(f"Invalid stack size format: {size_str}")
        
        value, unit = int(match.group(1)), match.group(2).upper()
        if unit == 'B':
            size_bytes = value
        elif unit == 'KB':
            size_bytes = value * 1024
        elif unit == 'MB':
            size_bytes = value * 1024 * 1024
        
        self.memory = bytearray(size_bytes)
        self.stack_pointer = size_bytes  # 栈顶初始指向最高地址（向下增长）
    
    def __setattr__(self, name, value):
        """拦截 __stacksize__ 的设置"""
        if name == '__stacksize__':
            if isinstance(value, str):
                self._parse_stack_size(value)
            else:
                raise TypeError("__stacksize__ must be a string like '1MB'")
        else:
            super().__setattr__(name, value)
    
    def reg(self, name, bits):
        """注册一个寄存器，bits 必须是 8/16/32/64"""
        if bits not in self._valid_sizes:
            raise InvalidSpecification(f"Invalid register size {bits} bits. Allowed: 8, 16, 32, 64")
        
        if name in self.registers:
            raise ValueError(f"Register {name} already exists")
        
        # 存储寄存器值（使用 int 类型，但限制位宽）
        self.registers[name] = {'size': bits, 'value': 0}
    
    def _get_reg_value(self, reg_name):
        """获取寄存器值"""
        if reg_name not in self.registers:
            raise ValueError(f"Register {reg_name} not found")
        return self.registers[reg_name]['value']
    
    def _set_reg_value(self, reg_name, value):
        """设置寄存器值（自动进行位宽截断）"""
        if reg_name not in self.registers:
            raise ValueError(f"Register {reg_name} not found")
        
        size = self.registers[reg_name]['size']
        mask = (1 << size) - 1
        self.registers[reg_name]['value'] = value & mask
        
        # 更新标志位（针对通用寄存器操作）
        self._update_flags(value & mask, size)
        return self.registers[reg_name]['value']
    
    def _update_flags(self, value, size):
        """更新状态标志位"""
        max_val = 1 << size
        self.flags['ZF'] = (value == 0)
        self.flags['SF'] = (value >> (size - 1)) == 1
        # CF 和 OF 需要根据具体操作更新，这里简单实现
    
    def _read_memory(self, address, size_bytes):
        """从内存读取数据（小端序）"""
        if address + size_bytes > len(self.memory):
            raise MemoryError("Stack overflow")
        value = 0
        for i in range(size_bytes):
            value |= (self.memory[address + i] << (i * 8))
        return value
    
    def _write_memory(self, address, value, size_bytes):
        """写入内存（小端序）"""
        if address + size_bytes > len(self.memory):
            raise MemoryError("Stack overflow")
        for i in range(size_bytes):
            self.memory[address + i] = (value >> (i * 8)) & 0xFF
    
    # ========== 指令收集和执行系统 ==========
    
    def _collect_instructions(self):
        """收集所有函数中的指令（通过解析源码）"""
        import inspect
        import sys
        
        # 获取调用栈帧
        frame = inspect.currentframe()
        caller_frame = frame.f_back.f_back if frame else None
        
        if not caller_frame:
            return
        
        # 获取调用模块的信息
        module = inspect.getmodule(caller_frame)
        if not module:
            return
        
        # 查找所有带有 _is_alabel 属性的函数
        for name, obj in module.__dict__.items():
            if hasattr(obj, '_is_alabel') and obj._is_alabel:
                # 注册标签
                self.register_label(name)
    
    def register_label(self, label_name, instruction_index=None):
        """注册标签"""
        if instruction_index is None:
            instruction_index = len(self.instructions)
        
        if label_name in self.labels:
            raise AlabelError(f"Label '{label_name}' already exists")
        
        self.labels[label_name] = instruction_index
        return instruction_index
    
    def add_instruction(self, opcode, *args):
        """添加指令到指令序列"""
        self.instructions.append((opcode, args))
        return len(self.instructions) - 1
    
    def jmp(self, target):
        """jmp 无条件跳转"""
        # 如果 target 是字符串（标签名）
        if isinstance(target, str):
            if target in self.labels:
                self.program_counter = self.labels[target]
            else:
                # 如果是标签引用但还未定义，记录为待解析跳转
                self.add_instruction('jmp', target)
        # 如果 target 是整数（地址）
        elif isinstance(target, int):
            self.program_counter = target
        else:
            raise TypeError(f"Invalid jump target: {target}")
    
    def je(self, target):
        """je 相等时跳转（ZF=1）"""
        if self.flags['ZF']:
            self.jmp(target)
    
    def jne(self, target):
        """jne 不相等时跳转（ZF=0）"""
        if not self.flags['ZF']:
            self.jmp(target)
    
    def execute(self):
        """执行程序（从当前PC开始）"""
        self.running = True
        
        while self.running and self.program_counter < len(self.instructions):
            opcode, args = self.instructions[self.program_counter]
            self.program_counter += 1
            
            # 执行指令
            if opcode == 'mov':
                self.mov(*args)
            elif opcode == 'add':
                self.add(*args)
            elif opcode == 'sub':
                self.sub(*args)
            elif opcode == 'push':
                self.push(*args)
            elif opcode == 'pop':
                self.pop(*args)
            elif opcode == 'cmp':
                self.cmp(*args)
            elif opcode == 'jmp':
                target = args[0]
                if isinstance(target, str):
                    if target in self.labels:
                        self.program_counter = self.labels[target]
                    else:
                        raise AlabelError(f"Undefined label: {target}")
                else:
                    self.program_counter = target
            elif opcode == 'je':
                if self.flags['ZF']:
                    self.jmp(args[0])
            elif opcode == 'jne':
                if not self.flags['ZF']:
                    self.jmp(args[0])
            elif opcode == 'inc':
                self.inc(*args)
            elif opcode == 'dec':
                self.dec(*args)
            elif opcode == 'and':
                self.andop(*args)
            elif opcode == 'or':
                self.orop(*args)
            elif opcode == 'xor':
                self.xor(*args)
            elif opcode == 'not':
                self.notop(*args)
            elif opcode == 'nop':
                self.nop()
    
    def reset(self):
        """重置虚拟机状态"""
        self.program_counter = 0
        self.running = False
        
        # 重置寄存器
        for reg in self.registers:
            self.registers[reg]['value'] = 0
        
        # 重置标志位
        self.flags = {
            'ZF': False,
            'CF': False,
            'OF': False,
            'SF': False
        }
        
        # 重置栈
        self.stack_pointer = len(self.memory)
        
        # 清空指令和标签（可选）
        # self.instructions = []
        # self.labels = {}
    
    # ========== 标准汇编指令实现 ==========
    
    def mov(self, dest, src):
        """mov 指令：将 src 的值移动到 dest"""
        # 处理立即数
        if isinstance(src, int):
            src_val = src
        # 处理寄存器
        elif isinstance(src, str) and src.startswith('R'):
            src_val = self._get_reg_value(src)
        else:
            raise TypeError(f"Invalid source: {src}")
        
        # 目标为寄存器
        if isinstance(dest, str) and dest.startswith('R'):
            self._set_reg_value(dest, src_val)
        else:
            raise TypeError(f"Invalid destination: {dest}")
        
        # 记录指令（如果不是在execute中执行）
        if not hasattr(self, '_in_execution'):
            self.add_instruction('mov', dest, src)
    
    def add(self, dest, src):
        """add 指令：dest = dest + src"""
        dest_val = self._get_reg_value(dest)
        if isinstance(src, int):
            src_val = src
        elif isinstance(src, str) and src.startswith('R'):
            src_val = self._get_reg_value(src)
        else:
            raise TypeError(f"Invalid source: {src}")
        
        result = dest_val + src_val
        size = self.registers[dest]['size']
        mask = (1 << size) - 1
        
        # 更新进位和溢出标志
        self.flags['CF'] = (result > mask)
        self.flags['OF'] = ((dest_val ^ result) & (src_val ^ result) & (1 << (size-1))) != 0
        
        self._set_reg_value(dest, result)
        
        if not hasattr(self, '_in_execution'):
            self.add_instruction('add', dest, src)
    
    def sub(self, dest, src):
        """sub 指令：dest = dest - src"""
        dest_val = self._get_reg_value(dest)
        if isinstance(src, int):
            src_val = src
        elif isinstance(src, str) and src.startswith('R'):
            src_val = self._get_reg_value(src)
        else:
            raise TypeError(f"Invalid source: {src}")
        
        result = dest_val - src_val
        size = self.registers[dest]['size']
        
        # 更新借位标志
        self.flags['CF'] = (dest_val < src_val)
        
        self._set_reg_value(dest, result)
        
        if not hasattr(self, '_in_execution'):
            self.add_instruction('sub', dest, src)
    
    def push(self, src):
        """push 指令：将 src 压栈"""
        if isinstance(src, str) and src.startswith('R'):
            value = self._get_reg_value(src)
            size_bytes = self.registers[src]['size'] // 8
        elif isinstance(src, int):
            value = src
            size_bytes = 4  # 默认 4 字节
        else:
            raise TypeError(f"Invalid source: {src}")
        
        self.stack_pointer -= size_bytes
        self._write_memory(self.stack_pointer, value, size_bytes)
        
        if not hasattr(self, '_in_execution'):
            self.add_instruction('push', src)
    
    def pop(self, dest):
        """pop 指令：出栈到 dest"""
        if not (isinstance(dest, str) and dest.startswith('R')):
            raise TypeError(f"Invalid destination: {dest}")
        
        size_bytes = self.registers[dest]['size'] // 8
        value = self._read_memory(self.stack_pointer, size_bytes)
        self._set_reg_value(dest, value)
        self.stack_pointer += size_bytes
        
        if not hasattr(self, '_in_execution'):
            self.add_instruction('pop', dest)
    
    def cmp(self, left, right):
        """cmp 指令：比较 left 和 right，设置标志位"""
        if isinstance(left, str) and left.startswith('R'):
            left_val = self._get_reg_value(left)
        else:
            left_val = left
        
        if isinstance(right, str) and right.startswith('R'):
            right_val = self._get_reg_value(right)
        else:
            right_val = right
        
        result = left_val - right_val
        size = max(64, left_val.bit_length(), right_val.bit_length())  # 临时尺寸
        
        self.flags['ZF'] = (result == 0)
        self.flags['SF'] = (result < 0)
        self.flags['CF'] = (left_val < right_val)
        
        if not hasattr(self, '_in_execution'):
            self.add_instruction('cmp', left, right)
    
    def inc(self, reg):
        """inc 寄存器自增 1"""
        val = self._get_reg_value(reg)
        self._set_reg_value(reg, val + 1)
        
        if not hasattr(self, '_in_execution'):
            self.add_instruction('inc', reg)
    
    def dec(self, reg):
        """dec 寄存器自减 1"""
        val = self._get_reg_value(reg)
        self._set_reg_value(reg, val - 1)
        
        if not hasattr(self, '_in_execution'):
            self.add_instruction('dec', reg)
    
    def andop(self, dest, src):
        """and 逻辑与"""
        dest_val = self._get_reg_value(dest)
        src_val = self._get_reg_value(src) if isinstance(src, str) else src
        self._set_reg_value(dest, dest_val & src_val)
        
        if not hasattr(self, '_in_execution'):
            self.add_instruction('and', dest, src)
    
    def orop(self, dest, src):
        """or 逻辑或"""
        dest_val = self._get_reg_value(dest)
        src_val = self._get_reg_value(src) if isinstance(src, str) else src
        self._set_reg_value(dest, dest_val | src_val)
        
        if not hasattr(self, '_in_execution'):
            self.add_instruction('or', dest, src)
    
    def xor(self, dest, src):
        """xor 异或"""
        dest_val = self._get_reg_value(dest)
        src_val = self._get_reg_value(src) if isinstance(src, str) else src
        self._set_reg_value(dest, dest_val ^ src_val)
        
        if not hasattr(self, '_in_execution'):
            self.add_instruction('xor', dest, src)
    
    def notop(self, dest):
        """not 按位取反"""
        val = self._get_reg_value(dest)
        size = self.registers[dest]['size']
        mask = (1 << size) - 1
        self._set_reg_value(dest, (~val) & mask)
        
        if not hasattr(self, '_in_execution'):
            self.add_instruction('not', dest)
    
    def nop(self):
        """nop 空操作"""
        if not hasattr(self, '_in_execution'):
            self.add_instruction('nop')

# 全局单例
_avm = AVM()

# 将 avm 实例暴露给用户
def avm():
    return _avm

# 暴露标准指令接口
def mov(dest, src):
    _avm.mov(dest, src)

def add(dest, src):
    _avm.add(dest, src)

def sub(dest, src):
    _avm.sub(dest, src)

def push(src):
    _avm.push(src)

def pop(dest):
    _avm.pop(dest)

def cmp(left, right):
    _avm.cmp(left, right)

def jmp(target):
    _avm.jmp(target)

def je(target):
    _avm.je(target)

def jne(target):
    _avm.jne(target)

def inc(reg):
    _avm.inc(reg)

def dec(reg):
    _avm.dec(reg)

def andop(dest, src):
    _avm.andop(dest, src)

def orop(dest, src):
    _avm.orop(dest, src)

def xorop(dest, src):
    _avm.xor(dest, src)

def notop(dest):
    _avm.notop(dest)

def nop():
    _avm.nop()

def reglabel(label_name):
    """注册标签的便捷函数"""
    _avm.register_label(label_name)

def execute():
    """执行程序"""
    _avm.execute()

def reset():
    """重置虚拟机"""
    _avm.reset()

# 导出公开 API
__all__ = [
    'AVM', 'InvalidSpecification', 'AlabelError', 'alabel', 'avm',
    'mov', 'add', 'sub', 'push', 'pop', 'cmp',
    'jmp', 'je', 'jne', 'inc', 'dec',
    'andop', 'orop', 'xorop', 'notop', 'nop',
    'reglabel', 'execute', 'reset'
]
