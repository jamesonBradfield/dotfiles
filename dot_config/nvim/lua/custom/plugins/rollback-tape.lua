vim.pack.add { 'https://github.com/jamesonBradfield/rollback-tape' }

require('rollback-tape').setup {}

-- Open the tape for the current buffer. Related commands:
--   :RollbackTapeCommit  rewind the buffer and apply the tape
--   :RollbackTapeApply   apply the tape to a visual selection
--   :RollbackTapeClose   close the tape UI
--   :RollbackTapeStop    stop the tape and clear state
vim.keymap.set('n', '<leader>m', '<cmd>RollbackTape<CR>', { desc = 'Open rollback tape' })
